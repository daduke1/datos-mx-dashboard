"""Cliente del API del Banco de Indicadores del INEGI (versión 2.0).

Documentación oficial: https://www.inegi.org.mx/servicios/api-indicadores/

Lo que hay que saber del API:

- El token viaja **dentro de la dirección**, no en un encabezado::

      .../INDICATOR/{ids}/es/{área}/{recientes}/BIE-BISE/2.0/{token}?type=json

  Por eso este cliente nunca devuelve ni registra la dirección completa:
  siempre la entrega con ``<token>`` en lugar del valor real.
- Se pueden pedir varios indicadores en una consulta, separados por comas.
- No acepta rango de fechas: o el último dato (``recientes=true``) o la serie
  completa (``recientes=false``).
- El banco de datos es ``BIE-BISE`` (o ``BISE``). ``BIE`` a secas ya no responde.
- Los periodos llegan como ``aaaa/mm`` (en las series trimestrales, ``mm`` es
  el número de trimestre) y los valores como texto con muchos decimales.
- Los errores llegan como una lista de textos, por ejemplo
  ``["ErrorInfo:No se encontraron resultados", ..., "ErrorCode:100"]``.
- El INEGI no documenta límites de consultas, así que el cliente se impone uno
  propio: al menos un segundo entre peticiones.

El cliente devuelve la respuesta tal cual: tipar y limpiar es trabajo de dbt.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from typing import Any

import httpx

from datos_mx.config import INEGI_BASE_URL

log = logging.getLogger(__name__)

MAX_INDICATORS_PER_REQUEST = 10
TOKEN_PLACEHOLDER = "<token>"
NATIONAL = "00"


class InegiError(RuntimeError):
    """El API respondió con un error que reintentar no arregla."""


@dataclass(frozen=True)
class InegiResponse:
    """Una respuesta del API junto con lo necesario para rastrear su origen."""

    url: str  # con el token reemplazado por ``<token>``
    indicator_ids: tuple[str, ...]
    body: dict[str, Any]


def chunked(items: Sequence[str], size: int) -> Iterator[tuple[str, ...]]:
    for start in range(0, len(items), size):
        yield tuple(items[start : start + size])


class InegiClient:
    def __init__(
        self,
        token: str,
        *,
        base_url: str = INEGI_BASE_URL,
        transport: httpx.BaseTransport | None = None,
        max_retries: int = 4,
        min_interval: float = 1.0,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        # ``transport``, ``sleep`` y ``clock`` se pueden reemplazar en los tests
        # para no tocar la red ni esperar de verdad.
        self._token = token
        self._http = httpx.Client(
            base_url=base_url.rstrip("/"),
            headers={"Accept": "application/json"},
            timeout=httpx.Timeout(60.0),
            transport=transport,
        )
        self._max_retries = max_retries
        self._min_interval = min_interval
        self._sleep = sleep
        self._clock = clock
        self._last_request: float | None = None
        # httpx escribe cada dirección consultada en el log de nivel INFO, y en
        # este API la dirección trae el token. Se sube el nivel para que nunca
        # llegue a la terminal ni a los logs de Airflow.
        logging.getLogger("httpx").setLevel(logging.WARNING)

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> InegiClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def fetch(
        self,
        indicator_ids: Sequence[str],
        *,
        latest_only: bool = False,
        area: str = NATIONAL,
    ) -> Iterator[InegiResponse]:
        """Las series completas (o solo el último dato) de los indicadores pedidos."""
        if not indicator_ids:
            raise ValueError("Se necesita al menos un indicador")

        for chunk in chunked(list(indicator_ids), MAX_INDICATORS_PER_REQUEST):
            path = (
                f"/INDICATOR/{','.join(chunk)}/es/{area}/{str(latest_only).lower()}"
                f"/BIE-BISE/2.0/{{token}}?type=json"
            )
            body = self._get(path)
            yield InegiResponse(
                url=self._public_url(path),
                indicator_ids=chunk,
                body=body,
            )

    def _public_url(self, path: str) -> str:
        base = str(self._http.base_url).rstrip("/")
        return f"{base}{path.format(token=TOKEN_PLACEHOLDER)}"

    def _redact(self, text: str) -> str:
        return text.replace(self._token, TOKEN_PLACEHOLDER) if self._token else text

    def _get(self, path: str) -> dict[str, Any]:
        """GET con reintentos para errores de red y del servidor, esperando cada vez más."""
        for attempt in range(self._max_retries + 1):
            is_last = attempt == self._max_retries
            self._respect_min_interval()
            try:
                response = self._http.get(path.format(token=self._token))
            except httpx.TransportError as error:
                if is_last:
                    # ``from None``: la excepción original puede traer la dirección.
                    raise InegiError(
                        f"Sin conexión con el INEGI: {self._redact(str(error))}"
                    ) from None
                self._wait(2.0**attempt, f"error de red ({type(error).__name__})")
                continue

            if response.status_code >= 500 and not is_last:
                self._wait(2.0**attempt, f"HTTP {response.status_code}")
                continue

            body = _json_or_none(response)
            if response.status_code == 200 and isinstance(body, dict) and "Series" in body:
                return body

            # Token inválido, indicador inexistente o una respuesta con otra
            # forma: reintentar no lo arregla. El mensaje no incluye el token.
            detail = _error_message(body) or response.text[:200]
            raise InegiError(
                f"El INEGI respondió HTTP {response.status_code}: {self._redact(detail)}"
            )

        raise AssertionError("inalcanzable")  # pragma: no cover

    def _respect_min_interval(self) -> None:
        now = self._clock()
        if self._last_request is not None:
            remaining = self._min_interval - (now - self._last_request)
            if remaining > 0:
                self._sleep(remaining)
                now = self._clock()
        self._last_request = now

    def _wait(self, seconds: float, reason: str) -> None:
        log.warning("Reintento en %.0f s por %s", seconds, reason)
        self._sleep(seconds)


def _json_or_none(response: httpx.Response) -> Any:
    try:
        return response.json()
    except ValueError:
        return None


def _error_message(body: Any) -> str:
    """Convierte ``["ErrorInfo:...", "ErrorCode:100"]`` en un texto legible."""
    if not isinstance(body, list):
        return ""
    fields = dict(item.split(":", 1) for item in body if isinstance(item, str) and ":" in item)
    message = fields.get("ErrorInfo", "").strip()
    code = fields.get("ErrorCode", "").strip()
    return f"{message} (código {code})" if message and code else message
