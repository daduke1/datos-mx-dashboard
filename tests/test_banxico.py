"""Tests del cliente de Banxico. No tocan la red: httpx.MockTransport responde en su lugar."""

from __future__ import annotations

from datetime import date

import httpx
import pytest

from datos_mx.banxico import BanxicoClient, BanxicoError, BanxicoRateLimitError

TOKEN = "t" * 64
START, END = date(2026, 12, 1), date(2026, 12, 31)
EMPTY = {"bmx": {"series": []}}


def make_client(handler, **kwargs) -> tuple[BanxicoClient, list[float]]:
    """Cliente con respuestas simuladas. La lista registra las esperas en vez de dormir."""
    waits: list[float] = []
    client = BanxicoClient(
        TOKEN,
        base_url="https://banxico.test/v1",
        transport=httpx.MockTransport(handler),
        sleep=waits.append,
        **kwargs,
    )
    return client, waits


def test_arma_la_url_y_manda_el_token_en_el_encabezado():
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=EMPTY)

    client, _ = make_client(handler)
    responses = list(client.fetch_range(["SF43718", "SF61745"], START, END))

    assert requests[0].url.path == "/v1/series/SF43718,SF61745/datos/2026-12-01/2026-12-31"
    assert requests[0].headers["Bmx-Token"] == TOKEN
    assert TOKEN not in str(requests[0].url)
    assert responses[0].series_ids == ("SF43718", "SF61745")
    assert responses[0].body == EMPTY


def test_parte_la_consulta_cuando_hay_mas_de_20_series():
    paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        return httpx.Response(200, json=EMPTY)

    client, _ = make_client(handler)
    series = [f"SF{n}" for n in range(45)]
    responses = list(client.fetch_range(series, START, END))

    assert [len(r.series_ids) for r in responses] == [20, 20, 5]
    assert len(paths) == 3


def test_espera_lo_que_pide_banxico_cuando_se_excede_el_limite():
    attempts = iter(
        [
            httpx.Response(
                400,
                headers={"Bmx-secondsToReset": "55"},
                json={"error": {"mensaje": "Límite de consultas superado.", "secondsToReset": 54}},
            ),
            httpx.Response(200, json=EMPTY),
        ]
    )
    client, waits = make_client(lambda request: next(attempts))

    responses = list(client.fetch_range(["SF43718"], START, END))

    assert len(responses) == 1
    assert waits == [56]  # lo que pidió Banxico más un segundo de margen


def test_lee_la_espera_del_cuerpo_si_falta_el_encabezado():
    attempts = iter(
        [
            httpx.Response(400, json={"error": {"secondsToReset": 10}}),
            httpx.Response(200, json=EMPTY),
        ]
    )
    client, waits = make_client(lambda request: next(attempts))

    list(client.fetch_range(["SF43718"], START, END))

    assert waits == [11]


def test_falla_si_el_bloqueo_es_demasiado_largo():
    # Miles de segundos significa que se agotó el límite diario: no tiene caso esperar.
    client, waits = make_client(
        lambda request: httpx.Response(400, headers={"Bmx-secondsToReset": "30000"})
    )

    with pytest.raises(BanxicoRateLimitError):
        list(client.fetch_range(["SF43718"], START, END))
    assert waits == []


def test_reintenta_errores_del_servidor_esperando_cada_vez_mas():
    attempts = iter([httpx.Response(503), httpx.Response(502), httpx.Response(200, json=EMPTY)])
    client, waits = make_client(lambda request: next(attempts))

    list(client.fetch_range(["SF43718"], START, END))

    assert waits == [1, 2]


def test_reintenta_errores_de_red_y_se_rinde_al_final():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("sin respuesta")

    client, waits = make_client(handler, max_retries=2)

    with pytest.raises(BanxicoError, match="Sin conexión"):
        list(client.fetch_range(["SF43718"], START, END))
    assert waits == [1, 2]


def test_token_invalido_falla_de_inmediato_y_no_filtra_el_token():
    body = {"error": {"mensaje": "Token inválido", "detalle": "El token enviado no es válido."}}
    client, waits = make_client(lambda request: httpx.Response(400, json=body))

    with pytest.raises(BanxicoError) as error:
        list(client.fetch_range(["SF43718"], START, END))

    assert "Token inválido" in str(error.value)
    assert TOKEN not in str(error.value)
    assert waits == []  # reintentar no arregla un token malo


def test_rechaza_un_rango_invertido():
    client, _ = make_client(lambda request: httpx.Response(200, json=EMPTY))

    with pytest.raises(ValueError, match="invertido"):
        list(client.fetch_range(["SF43718"], END, START))
