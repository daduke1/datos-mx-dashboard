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

DATASET = Path("banxico") / "series_datos"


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

    # Se escribe en un archivo temporal y luego se renombra: si el proceso
    # muere a medias, nunca queda un JSON incompleto que rompa a dbt.
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, path)
    return path
