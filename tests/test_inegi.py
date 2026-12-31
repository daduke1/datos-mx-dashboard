"""Tests del cliente del INEGI. Usan respuestas simuladas: no tocan la red."""

from __future__ import annotations

import json
import logging

import httpx
import pytest

from datos_mx import pipeline
from datos_mx.inegi import InegiClient, InegiError

TOKEN = "0a1b2c3d-secreto-de-prueba"
NOT_FOUND = [
    "ErrorInfo:No se encontraron resultados",
    "ErrorDetails:No se encontraron resultados",
    "ErrorCode:100",
]


def make_client(handler, **kwargs) -> tuple[InegiClient, list[float]]:
    sleeps: list[float] = []
    client = InegiClient(
        TOKEN,
        base_url="https://inegi.test/api",
        transport=httpx.MockTransport(handler),
        sleep=sleeps.append,
        clock=lambda: 0.0,
        **kwargs,
    )
    return client, sleeps


def test_arma_la_direccion_con_el_token_y_lo_oculta_en_la_respuesta(inegi_sample_body):
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=inegi_sample_body)

    client, _ = make_client(handler)
    (response,) = client.fetch(["735879", "444612"])

    assert str(requests[0].url) == (
        f"https://inegi.test/api/INDICATOR/735879,444612/es/00/false/BIE-BISE/2.0/{TOKEN}?type=json"
    )
    # Lo que sale del cliente (y termina en bronze) nunca trae el token.
    assert TOKEN not in response.url
    assert response.url == (
        "https://inegi.test/api/INDICATOR/735879,444612/es/00/false/BIE-BISE/2.0/<token>?type=json"
    )
    assert response.body == inegi_sample_body


def test_solo_el_ultimo_dato_pide_recientes_true(inegi_sample_body):
    paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        return httpx.Response(200, json=inegi_sample_body)

    client, _ = make_client(handler)
    list(client.fetch(["735879"], latest_only=True))

    assert "/es/00/true/BIE-BISE/" in paths[0]


def test_parte_la_lista_en_consultas_de_10_y_espera_entre_ellas(inegi_sample_body):
    client, sleeps = make_client(lambda request: httpx.Response(200, json=inegi_sample_body))

    responses = list(client.fetch([str(n) for n in range(25)]))

    assert [len(r.indicator_ids) for r in responses] == [10, 10, 5]
    # Límite propio: un segundo entre peticiones (el INEGI no documenta el suyo).
    assert sleeps == [1.0, 1.0]


def test_reintenta_errores_del_servidor_y_de_red(inegi_sample_body):
    attempts = iter(
        [
            httpx.Response(503),
            httpx.ConnectError("sin red"),
            httpx.Response(200, json=inegi_sample_body),
        ]
    )

    def handler(request: httpx.Request) -> httpx.Response:
        result = next(attempts)
        if isinstance(result, Exception):
            raise result
        return result

    client, sleeps = make_client(handler, min_interval=0)
    (response,) = client.fetch(["735879"])

    assert response.body == inegi_sample_body
    assert sleeps == [1.0, 2.0]


def test_indicador_inexistente_falla_de_inmediato_con_el_mensaje_del_inegi():
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(400, json=NOT_FOUND)

    client, _ = make_client(handler)
    with pytest.raises(InegiError, match=r"HTTP 400: No se encontraron resultados \(código 100\)"):
        list(client.fetch(["999"]))
    assert calls == 1


def test_una_respuesta_200_sin_series_es_un_error():
    client, _ = make_client(lambda request: httpx.Response(200, json=NOT_FOUND))
    with pytest.raises(InegiError, match="No se encontraron resultados"):
        list(client.fetch(["999"]))


@pytest.mark.parametrize(
    "handler",
    [
        # El servidor repite la dirección (con el token) en su mensaje de error.
        lambda request: httpx.Response(403, text=f"Forbidden: {request.url}"),
        lambda request: httpx.Response(500, text=f"Error en {request.url}"),
    ],
)
def test_el_token_no_aparece_en_los_errores(handler):
    client, _ = make_client(handler, min_interval=0)
    with pytest.raises(InegiError) as error:
        list(client.fetch(["735879"]))
    assert TOKEN not in str(error.value)
    assert "<token>" in str(error.value)


def test_el_token_no_aparece_en_errores_de_red_ni_en_su_causa():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"no se pudo conectar a {request.url}")

    client, _ = make_client(handler, min_interval=0)
    with pytest.raises(InegiError) as error:
        list(client.fetch(["735879"]))
    assert TOKEN not in str(error.value)
    # Sin excepción encadenada: el traceback no puede mostrar la dirección original.
    assert error.value.__cause__ is None
    assert error.value.__suppress_context__


def test_el_token_no_aparece_en_los_logs(inegi_sample_body, caplog):
    # httpx registra cada dirección en nivel INFO; el cliente lo apaga.
    logging.getLogger("httpx").setLevel(logging.INFO)
    attempts = iter([httpx.Response(502), httpx.Response(200, json=inegi_sample_body)])
    client, _ = make_client(lambda request: next(attempts), min_interval=0)

    with caplog.at_level(logging.DEBUG, logger="datos_mx"), caplog.at_level(logging.INFO):
        list(client.fetch(["735879"]))

    assert caplog.records  # el reintento sí se registra
    assert TOKEN not in caplog.text


def test_sin_indicadores_es_un_error_de_uso():
    client, _ = make_client(lambda request: httpx.Response(200, json={"Series": []}))
    with pytest.raises(ValueError):
        list(client.fetch([]))


# ---------- Bronze ----------


def test_bronze_guarda_la_respuesta_sin_cambios_y_sin_token(settings, inegi_sample_body):
    client, _ = make_client(lambda request: httpx.Response(200, json=inegi_sample_body))
    for _ in range(2):  # repetir la corrida reemplaza el archivo
        paths = pipeline.ingest_inegi(
            ingestion_date=pipeline.date(2026, 12, 31), client=client, settings=settings
        )

    assert [str(p.relative_to(settings.bronze_dir)) for p in paths] == [
        "inegi/indicadores/fecha_ingesta=2026-12-31/series_completas_00.json"
    ]
    assert len(list(settings.bronze_dir.rglob("*.json"))) == 1
    text = paths[0].read_text(encoding="utf-8")
    document = json.loads(text)
    assert document["respuesta"] == inegi_sample_body
    assert document["metadata"]["series"][0] == "735879"
    assert TOKEN not in text


def test_pide_los_indicadores_del_catalogo(settings):
    assert pipeline.read_series_ids(settings.inegi_catalog)[:2] == ["735879", "735904"]


def test_sin_token_el_error_dice_como_conseguirlo(settings, monkeypatch):
    monkeypatch.delenv("INEGI_TOKEN", raising=False)
    with pytest.raises(RuntimeError, match="INEGI_TOKEN"):
        pipeline.ingest_inegi(settings=settings)
