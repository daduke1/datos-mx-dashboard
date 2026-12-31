"""Capa bronze: la respuesta del API guardada sin cambios.

Cada respuesta se guarda en un archivo JSON dentro de una carpeta por fecha de
ingesta::

    data/bronze/banxico/series_datos/fecha_ingesta=2026-12-31/2026-11-16_2026-12-31_00.json

El archivo tiene dos partes: ``metadata`` (cuándo y qué se pidió) y
``respuesta`` (el JSON de Banxico, intacto). Guardar el original permite
corregir un error de limpieza sin volver a consultar el API.

La idempotencia sale del nombre del archivo: la misma corrida (misma fecha de
ingesta y mismo rango) escribe siempre en la misma ruta, así que repetirla
reemplaza el archivo en vez de crear otro.
"""

from __future__ import annotations

import json
import os
from datetime import UTC, date, datetime
from pathlib import Path

from datos_mx.banxico import BanxicoResponse
from datos_mx.inegi import InegiResponse

DATASET = Path("banxico") / "series_datos"
INEGI_DATASET = Path("inegi") / "indicadores"


def write_response(
    bronze_dir: Path,
    response: BanxicoResponse,
    *,
    start: date,
    end: date,
    ingestion_date: date,
    part: int,
    ingested_at: datetime | None = None,
) -> Path:
    ingested_at = ingested_at or datetime.now(UTC)
    folder = bronze_dir / DATASET / f"fecha_ingesta={ingestion_date.isoformat()}"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{start.isoformat()}_{end.isoformat()}_{part:02d}.json"

    document = {
        "metadata": {
            "fuente": "banxico_sie",
            "url": response.url,
            "series": list(response.series_ids),
            "desde": start.isoformat(),
            "hasta": end.isoformat(),
            "ingerido_en": ingested_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
        },
        "respuesta": response.body,
    }

    return _write_json(path, document)


def write_inegi_response(
    bronze_dir: Path,
    response: InegiResponse,
    *,
    ingestion_date: date,
    part: int,
    ingested_at: datetime | None = None,
) -> Path:
    """Guarda una respuesta del INEGI. El API no acepta rango de fechas, así que
    cada archivo trae las series completas y el nombre solo depende de la corrida::

        data/bronze/inegi/indicadores/fecha_ingesta=2026-12-31/series_completas_00.json
    """
    ingested_at = ingested_at or datetime.now(UTC)
    folder = bronze_dir / INEGI_DATASET / f"fecha_ingesta={ingestion_date.isoformat()}"
    folder.mkdir(parents=True, exist_ok=True)
    document = {
        "metadata": {
            "fuente": "inegi_indicadores",
            # La dirección ya viene sin el token (ver InegiClient).
            "url": response.url,
            "series": list(response.indicator_ids),
            "ingerido_en": ingested_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
        },
        "respuesta": response.body,
    }
    return _write_json(folder / f"series_completas_{part:02d}.json", document)


def _write_json(path: Path, document: dict) -> Path:
    # Se escribe en un archivo temporal y luego se renombra: si el proceso
    # muere a medias, nunca queda un JSON incompleto que rompa a dbt.
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, path)
    return path
