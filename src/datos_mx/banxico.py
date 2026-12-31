"""Cliente del API REST del SIE de Banxico.

Documentación oficial: https://www.banxico.org.mx/SieAPIRest/service/v1/

Lo que hay que saber del API:

- El token viaja en el encabezado ``Bmx-Token``.
- Se pueden pedir hasta 20 series por consulta, separadas por comas.
- Las fechas del rango van en la URL como ``aaaa-mm-dd``. En la respuesta llegan
  como ``dd/mm/aaaa`` y los valores como texto (``"19.8885"`` o ``"N/E"``).
- Si se excede el límite de consultas responde HTTP 400 con ``secondsToReset``
  en el cuerpo y en el encabezado ``Bmx-secondsToReset``.

El cliente devuelve la respuesta tal cual: tipar y limpiar es trabajo de dbt.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

import httpx

from datos_mx.config import BANXICO_BASE_URL

log = logging.getLogger(__name__)

MAX_SERIES_PER_REQUEST = 20


class BanxicoError(RuntimeError):
    """El API respondió con un error que reintentar no arregla."""


class BanxicoRateLimitError(BanxicoError):
    """Se excedió el límite de consultas y el bloqueo dura más de lo que vale la pena esperar."""


@dataclass(frozen=True)
class BanxicoResponse:
    """Una respuesta del API junto con lo necesario para rastrear su origen."""

    url: str
    series_ids: tuple[str, ...]
    body: dict[str, Any]


def chunked(items: Sequence[str], size: int) -> Iterator[tuple[str, ...]]:
    for start in range(0, len(items), size):
        yield tuple(items[start : start + size])


class BanxicoClient:
    def __init__(
        self,
        token: str,
        *,
        base_url: str = BANXICO_BASE_URL,
        transport: httpx.BaseTransport | None = None,
        max_retries: int = 4,
        max_rate_limit_wait: float = 330.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        # ``transport`` y ``sleep`` se pueden reemplazar en los tests para no
        # tocar la red ni esperar de verdad.
        self._http = httpx.Client(
            base_url=base_url.rstrip("/"),
            headers={"Bmx-Token": token, "Accept": "application/json"},
            timeout=httpx.Timeout(30.0),
            transport=transport,
        )
        self._max_retries = max_retries
        # La ventana más larga de Banxico es de 5 minutos. Si pide esperar más,
        # es el límite diario y conviene fallar en vez de quedarse colgado.
        self._max_rate_limit_wait = max_rate_limit_wait
        self._sleep = sleep

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> BanxicoClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def fetch_range(
        self, series_ids: Sequence[str], start: date, end: date
    ) -> Iterator[BanxicoResponse]:
        """Datos de las series entre dos fechas, una respuesta por cada 20 series."""
        if start > end:
            raise ValueError(f"El rango está invertido: {start} es posterior a {end}")
        if not series_ids:
            raise ValueError("Se necesita al menos una serie")

        for chunk in chunked(list(series_ids), MAX_SERIES_PER_REQUEST):
            path = f"/series/{','.join(chunk)}/datos/{start.isoformat()}/{end.isoformat()}"
            response = self._get(path)
            yield BanxicoResponse(url=str(response.url), series_ids=chunk, body=response.json())

    def _get(self, path: str) -> httpx.Response:
        """GET con reintentos: espera lo que pide Banxico o, si el error es otro, cada vez más."""
        for attempt in range(self._max_retries + 1):
            is_last = attempt == self._max_retries
            try:
                response = self._http.get(path)
            except httpx.TransportError as error:
                # Errores de red (timeout, conexión rechazada): vale la pena reintentar.
                if is_last:
                    raise BanxicoError(f"Sin conexión con Banxico: {error}") from error
                self._wait(2.0**attempt, f"error de red ({type(error).__name__})")
                continue

            if response.status_code == 200:
                return response

            seconds_to_reset = _seconds_to_reset(response)
            if seconds_to_reset is not None:
                if is_last or seconds_to_reset > self._max_rate_limit_wait:
                    raise BanxicoRateLimitError(
                        f"Límite de consultas excedido: Banxico pide esperar "
                        f"{seconds_to_reset:.0f} segundos"
                    )
                self._wait(seconds_to_reset + 1, "límite de consultas")
                continue

            if response.status_code >= 500 and not is_last:
                self._wait(2.0**attempt, f"HTTP {response.status_code}")
                continue

            # Cualquier otro error (token inválido, serie inexistente) no se
            # arregla reintentando. El mensaje no incluye el token.
            raise BanxicoError(
                f"Banxico respondió HTTP {response.status_code}: {_error_message(response)}"
            )

        raise AssertionError("inalcanzable")  # pragma: no cover

    def _wait(self, seconds: float, reason: str) -> None:
        log.warning("Reintento en %.0f s por %s", seconds, reason)
        self._sleep(seconds)


def _error_payload(response: httpx.Response) -> dict[str, Any]:
    try:
        error = response.json().get("error", {})
    except ValueError:
        return {}
    return error if isinstance(error, dict) else {}


def _seconds_to_reset(response: httpx.Response) -> float | None:
    """Segundos que Banxico pide esperar, o None si el error no es por límite de consultas."""
    raw = response.headers.get("Bmx-secondsToReset")
    if raw is None:
        raw = _error_payload(response).get("secondsToReset")
    try:
        return max(float(raw), 0.0)
    except (TypeError, ValueError):
        return None


def _error_message(response: httpx.Response) -> str:
    error = _error_payload(response)
    parts = [str(error[key]) for key in ("mensaje", "detalle") if error.get(key)]
    return " ".join(parts) or response.text[:200]
