"""Los tres pasos del pipeline: ingestar, transformar y exportar.

Airflow y la línea de comandos llaman a estas mismas funciones, así que la
lógica vive en un solo lugar y se puede probar sin levantar Airflow.
"""

from __future__ import annotations

import csv
import json
import logging
import os
import shutil
import subprocess
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb

from datos_mx import bronze
from datos_mx.banxico import BanxicoClient, BanxicoResponse
from datos_mx.config import Settings, get_banxico_token, get_inegi_token, get_settings
from datos_mx.inegi import InegiClient, InegiResponse

log = logging.getLogger(__name__)

# La corrida diaria vuelve a pedir los últimos 45 días. Así recoge los datos
# mensuales de inflación (que se publican con semanas de retraso), las
# correcciones de Banxico y los días que se hayan perdido por una falla.
DEFAULT_LOOKBACK_DAYS = 45


# Cómo se cita cada fuente. El dashboard lo muestra al pie.
SOURCES = {
    "banxico": {
        "nombre": "Banco de México, Sistema de Información Económica (SIE)",
        "url": "https://www.banxico.org.mx/SieInternet/",
    },
    "inegi": {
        "nombre": "INEGI, Banco de Indicadores",
        "url": "https://www.inegi.org.mx/app/indicadores/",
    },
}


def read_series_ids(catalog: Path) -> list[str]:
    """Las series a ingerir salen del mismo CSV que dbt carga como catálogo."""
    with catalog.open(encoding="utf-8", newline="") as file:
        return [row["serie_id"] for row in csv.DictReader(file)]


def ingest_banxico(
    start: date,
    end: date,
    *,
    ingestion_date: date | None = None,
    client: BanxicoClient | None = None,
    settings: Settings | None = None,
) -> list[Path]:
    """Descarga el rango de fechas y lo guarda en bronze. Devuelve los archivos escritos."""
    settings = settings or get_settings()
    ingestion_date = ingestion_date or datetime.now(UTC).date()
    series_ids = read_series_ids(settings.series_catalog)

    owns_client = client is None
    if client is None:
        client = BanxicoClient(get_banxico_token(), base_url=settings.banxico_base_url)
    try:
        paths = [
            bronze.write_response(
                settings.bronze_dir,
                response,
                start=start,
                end=end,
                ingestion_date=ingestion_date,
                part=part,
            )
            for part, response in enumerate(client.fetch_range(series_ids, start, end))
        ]
    finally:
        if owns_client:
            client.close()

    log.info("Bronze: %d archivo(s) para %s a %s", len(paths), start, end)
    return paths


def ingest_inegi(
    *,
    ingestion_date: date | None = None,
    client: InegiClient | None = None,
    settings: Settings | None = None,
) -> list[Path]:
    """Descarga las series completas del INEGI y las guarda en bronze.

    No recibe rango de fechas porque el API no lo acepta: cada corrida baja la
    historia completa de cada indicador (son pocos kilobytes). A cambio, las
    revisiones del INEGI a datos ya publicados llegan solas.
    """
    settings = settings or get_settings()
    ingestion_date = ingestion_date or datetime.now(UTC).date()
    indicator_ids = read_series_ids(settings.inegi_catalog)

    owns_client = client is None
    if client is None:
        client = InegiClient(get_inegi_token(), base_url=settings.inegi_base_url)
    try:
        paths = [
            bronze.write_inegi_response(
                settings.bronze_dir, response, ingestion_date=ingestion_date, part=part
            )
            for part, response in enumerate(client.fetch(indicator_ids))
        ]
    finally:
        if owns_client:
            client.close()

    log.info("Bronze: %d archivo(s) del INEGI", len(paths))
    return paths


def load_inegi_sample(sample: Path, *, settings: Settings | None = None) -> Path:
    """Carga en bronze una respuesta de ejemplo del INEGI, para probar sin token."""
    settings = settings or get_settings()
    body = json.loads(sample.read_text(encoding="utf-8"))
    updates = [
        datetime.strptime(series["LASTUPDATE"][:10], "%d/%m/%Y").date() for series in body["Series"]
    ]
    response = InegiResponse(
        url=f"file://{sample.name}",
        indicator_ids=tuple(series["INDICADOR"] for series in body["Series"]),
        body=body,
    )
    return bronze.write_inegi_response(
        settings.bronze_dir, response, ingestion_date=max(updates), part=0
    )


def load_sample(sample: Path, *, settings: Settings | None = None) -> Path:
    """Carga en bronze una respuesta de ejemplo, para probar el pipeline sin token."""
    settings = settings or get_settings()
    body = json.loads(sample.read_text(encoding="utf-8"))
    dates = [
        datetime.strptime(point["fecha"], "%d/%m/%Y").date()
        for series in body["bmx"]["series"]
        for point in series.get("datos", [])
    ]
    response = BanxicoResponse(
        url=f"file://{sample.name}",
        series_ids=tuple(series["idSerie"] for series in body["bmx"]["series"]),
        body=body,
    )
    return bronze.write_response(
        settings.bronze_dir,
        response,
        start=min(dates),
        end=max(dates),
        ingestion_date=max(dates),
        part=0,
    )


def run_dbt(*, settings: Settings | None = None) -> None:
    """Corre ``dbt build``: carga el catálogo, construye silver y gold y ejecuta los tests."""
    settings = settings or get_settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)

    # DBT_BIN permite apuntar al dbt de otro entorno virtual (así corre en Docker).
    dbt = os.environ.get("DBT_BIN") or shutil.which("dbt")
    if not dbt:
        raise RuntimeError("No se encontró dbt. Instálalo con: uv sync --all-extras")

    env = {
        **os.environ,
        "DATOS_MX_BRONZE_DIR": str(settings.bronze_dir.resolve()),
        "DATOS_MX_WAREHOUSE": str(settings.warehouse_path.resolve()),
    }
    subprocess.run(
        [
            dbt,
            "build",
            "--project-dir",
            str(settings.dbt_dir),
            "--profiles-dir",
            str(settings.dbt_dir),
            # Lo que dbt genera (compilados y logs) va a la carpeta de datos, no
            # a la del código: funciona aunque el código esté montado como solo
            # lectura, como pasa en Docker.
            "--target-path",
            str(settings.data_dir.resolve() / "dbt" / "target"),
            "--log-path",
            str(settings.data_dir.resolve() / "dbt" / "logs"),
        ],
        check=True,
        env=env,
    )


def export_dashboard_data(*, settings: Settings | None = None) -> Path:
    """Escribe en un JSON lo que el dashboard necesita de la capa gold.

    El dashboard es una página estática: no consulta la base de datos, solo
    lee este archivo. Por eso se puede publicar gratis y no se cae.
    """
    settings = settings or get_settings()
    con = duckdb.connect(str(settings.warehouse_path), read_only=True)
    try:
        series = _rows(
            con,
            """
            select
                d.serie_id, d.clave, d.nombre, d.fuente, d.categoria, d.frecuencia, d.unidad,
                list(strftime(f.fecha, '%Y-%m-%d') order by f.fecha) as fechas,
                list(f.valor order by f.fecha) as valores
            from gold.dim_series as d
            inner join gold.fct_series_economicas as f using (serie_id)
            group by all
            order by d.clave
            """,
        )
        indicators = _rows(
            con,
            """
            select
                clave, nombre, fuente, unidad, frecuencia,
                strftime(fecha, '%Y-%m-%d') as fecha, valor,
                strftime(fecha_anterior, '%Y-%m-%d') as fecha_anterior, valor_anterior,
                strftime(fecha_hace_un_anio, '%Y-%m-%d') as fecha_hace_un_anio,
                valor_hace_un_anio
            from gold.rpt_indicadores_recientes
            order by clave
            """,
        )
        (updated_at,) = con.execute(
            "select strftime(max(ingerido_en), '%Y-%m-%dT%H:%M:%SZ') "
            "from gold.fct_series_economicas"
        ).fetchone()
    finally:
        con.close()

    payload = {
        "fuente": "Banco de México, Sistema de Información Económica (SIE)",
        "fuente_url": "https://www.banxico.org.mx/SieInternet/",
        "fuentes": SOURCES,
        "actualizado_en": updated_at,
        "indicadores": indicators,
        "series": series,
    }
    settings.dashboard_data_dir.mkdir(parents=True, exist_ok=True)
    path = settings.dashboard_data_dir / "datos.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), "utf-8")
    log.info("Dashboard: %d series exportadas a %s", len(series), path)
    return path


def _rows(con: duckdb.DuckDBPyConnection, sql: str) -> list[dict[str, Any]]:
    cursor = con.execute(sql)
    columns = [column[0] for column in cursor.description]
    return [dict(zip(columns, row, strict=True)) for row in cursor.fetchall()]


def default_window(end: date, lookback_days: int = DEFAULT_LOOKBACK_DAYS) -> tuple[date, date]:
    return end - timedelta(days=lookback_days), end
