"""Publicación en la nube: respaldo de bronze en S3, dashboard y gold en BigQuery.

El pipeline sigue trabajando en disco local con DuckDB. Este módulo solo copia
los resultados hacia afuera, y cada paso es independiente:

- ``sync_bronze_to_s3``: sube a S3 los archivos de bronze nuevos o cambiados.
- ``restore_bronze_from_s3``: baja a disco lo que falte (servidor nuevo).
- ``publish_dashboard``: sube la página estática al bucket que sirve CloudFront.
- ``publish_gold_to_bigquery``: reemplaza cada tabla gold en BigQuery.

Todo se configura con variables de entorno. Un paso sin configurar no falla:
avisa y se salta, así el mismo código corre en tu máquina sin cuentas de nube.
"""

from __future__ import annotations

import argparse
import logging
import mimetypes
import os
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb

from datos_mx.config import Settings, get_settings

log = logging.getLogger(__name__)

BRONZE_PREFIX = "bronze"
GOLD_SCHEMA = "gold"
# La página no lleva versión en los nombres de archivo, así que se pide a
# CloudFront y al navegador que no la guarden más de cinco minutos.
DASHBOARD_CACHE_CONTROL = "public, max-age=300"


class NotConfiguredError(RuntimeError):
    """Falta la variable de entorno que activa un paso de publicación."""


@dataclass(frozen=True)
class CloudSettings:
    s3_bucket: str | None  # bronze
    s3_dashboard_bucket: str | None  # página estática detrás de CloudFront
    bq_project: str | None
    bq_dataset: str


def get_cloud_settings() -> CloudSettings:
    def read(name: str) -> str | None:
        return os.environ.get(name, "").strip() or None

    return CloudSettings(
        s3_bucket=read("DATOS_MX_S3_BUCKET"),
        s3_dashboard_bucket=read("DATOS_MX_S3_DASHBOARD_BUCKET"),
        bq_project=read("DATOS_MX_BQ_PROJECT"),
        bq_dataset=read("DATOS_MX_BQ_DATASET") or "datos_mx_gold",
    )


def _require(value: str | None, variable: str) -> str:
    if not value:
        raise NotConfiguredError(f"Falta la variable de entorno {variable}")
    return value


def _s3_client() -> Any:
    try:
        import boto3
    except ImportError as error:  # pragma: no cover - depende de la instalación
        raise RuntimeError("Falta boto3. Instálalo con: uv sync --all-extras") from error
    # Las credenciales salen del rol de la máquina (o de tu perfil local de
    # AWS). Nunca se escriben llaves en el código ni en archivos del proyecto.
    return boto3.client("s3")


def _bigquery_client(project: str) -> Any:
    try:
        from google.cloud import bigquery
    except ImportError as error:  # pragma: no cover - depende de la instalación
        raise RuntimeError(
            "Falta google-cloud-bigquery. Instálalo con: uv sync --all-extras"
        ) from error
    return bigquery.Client(project=project)


def _list_objects(client: Any, bucket: str, prefix: str) -> dict[str, dict[str, Any]]:
    objects: dict[str, dict[str, Any]] = {}
    for page in client.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix):
        for item in page.get("Contents", []):
            objects[item["Key"]] = item
    return objects


def _local_files(folder: Path) -> list[Path]:
    if not folder.exists():
        return []
    # Los ".tmp" son escrituras a medias de bronze: no se respaldan.
    return sorted(p for p in folder.rglob("*") if p.is_file() and p.suffix != ".tmp")


def sync_bronze_to_s3(
    *,
    settings: Settings | None = None,
    cloud: CloudSettings | None = None,
    client: Any | None = None,
) -> list[str]:
    """Sube a S3 los archivos de bronze que falten o hayan cambiado.

    Reejecutarlo no duplica nada: la llave en S3 es la misma ruta que en disco,
    y un archivo solo se vuelve a subir si cambió de tamaño o es más reciente
    que su copia. Nunca borra en S3: es el respaldo.
    """
    settings = settings or get_settings()
    cloud = cloud or get_cloud_settings()
    bucket = _require(cloud.s3_bucket, "DATOS_MX_S3_BUCKET")
    client = client or _s3_client()

    remote = _list_objects(client, bucket, f"{BRONZE_PREFIX}/")
    uploaded = []
    for path in _local_files(settings.bronze_dir):
        key = f"{BRONZE_PREFIX}/{path.relative_to(settings.bronze_dir).as_posix()}"
        stat = path.stat()
        current = remote.get(key)
        if current is not None and current["Size"] == stat.st_size:
            modified = datetime.fromtimestamp(stat.st_mtime, UTC)
            if modified <= current["LastModified"]:
                continue
        client.upload_file(str(path), bucket, key)
        uploaded.append(key)
    log.info("S3: %d archivo(s) de bronze subidos a s3://%s", len(uploaded), bucket)
    return uploaded


def restore_bronze_from_s3(
    *,
    settings: Settings | None = None,
    cloud: CloudSettings | None = None,
    client: Any | None = None,
) -> list[Path]:
    """Baja de S3 los archivos de bronze que no estén en disco.

    Sirve para reconstruir todo en una máquina nueva: con bronze en disco,
    ``datos-mx transformar`` rehace silver y gold sin consultar las fuentes.
    """
    settings = settings or get_settings()
    cloud = cloud or get_cloud_settings()
    bucket = _require(cloud.s3_bucket, "DATOS_MX_S3_BUCKET")
    client = client or _s3_client()

    prefix = f"{BRONZE_PREFIX}/"
    downloaded = []
    for key, item in sorted(_list_objects(client, bucket, prefix).items()):
        if key.endswith("/"):
            continue
        path = settings.bronze_dir / key.removeprefix(prefix)
        if path.exists() and path.stat().st_size == item["Size"]:
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        # Mismo cuidado que al escribir bronze: primero a un temporal.
        temporary = path.with_name(path.name + ".tmp")
        client.download_file(bucket, key, str(temporary))
        os.replace(temporary, path)
        downloaded.append(path)
    log.info("S3: %d archivo(s) de bronze restaurados desde s3://%s", len(downloaded), bucket)
    return downloaded


def publish_dashboard(
    *,
    settings: Settings | None = None,
    cloud: CloudSettings | None = None,
    client: Any | None = None,
) -> list[str]:
    """Sube la página estática (HTML, CSS, JavaScript y su JSON) al bucket del dashboard."""
    settings = settings or get_settings()
    cloud = cloud or get_cloud_settings()
    bucket = _require(cloud.s3_dashboard_bucket, "DATOS_MX_S3_DASHBOARD_BUCKET")
    client = client or _s3_client()

    folder = settings.dashboard_data_dir.parent
    if not (settings.dashboard_data_dir / "datos.json").exists():
        raise RuntimeError("No existe dashboard/data/datos.json. Corre antes: datos-mx exportar")
    keys = []
    for path in _local_files(folder):
        key = path.relative_to(folder).as_posix()
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if content_type.startswith("text/") or content_type == "application/json":
            content_type += "; charset=utf-8"
        client.upload_file(
            str(path),
            bucket,
            key,
            ExtraArgs={"ContentType": content_type, "CacheControl": DASHBOARD_CACHE_CONTROL},
        )
        keys.append(key)
    log.info("S3: dashboard publicado, %d archivo(s) en s3://%s", len(keys), bucket)
    return keys


def gold_tables(con: duckdb.DuckDBPyConnection) -> list[str]:
    rows = con.execute(
        "select table_name from information_schema.tables "
        "where table_schema = ? and table_type = 'BASE TABLE' order by table_name",
        [GOLD_SCHEMA],
    ).fetchall()
    return [name for (name,) in rows]


def export_gold_table(con: duckdb.DuckDBPyConnection, table: str, path: Path) -> int:
    """Escribe una tabla gold en Parquet y devuelve cuántas filas tiene.

    DuckDB guarda las marcas de tiempo sin zona horaria, pero aquí siempre son
    UTC. Se declaran como tales para que BigQuery las cargue como TIMESTAMP y
    no como DATETIME.
    """
    columns = con.execute(
        "select column_name, data_type from information_schema.columns "
        "where table_schema = ? and table_name = ? order by ordinal_position",
        [GOLD_SCHEMA, table],
    ).fetchall()
    selected = ", ".join(
        f'"{name}"::timestamptz as "{name}"' if data_type == "TIMESTAMP" else f'"{name}"'
        for name, data_type in columns
    )
    con.execute("set TimeZone = 'UTC'")
    target = str(path).replace("'", "''")
    con.execute(
        f"copy (select {selected} from {GOLD_SCHEMA}.\"{table}\") to '{target}' (format parquet)"
    )
    (rows,) = con.execute(f'select count(*) from {GOLD_SCHEMA}."{table}"').fetchone()
    return rows


def publish_gold_to_bigquery(
    *,
    settings: Settings | None = None,
    cloud: CloudSettings | None = None,
    client: Any | None = None,
) -> dict[str, int]:
    """Reemplaza en BigQuery cada tabla del esquema gold. Devuelve filas por tabla.

    Publica todas las tablas que existan en gold, sin lista fija: una tabla
    nueva en dbt aparece en BigQuery en la siguiente corrida. Cada tabla se
    carga con un trabajo de carga que la reemplaza completa (``WRITE_TRUNCATE``),
    así que repetir la publicación no duplica filas y quien consulta nunca ve
    una tabla a medias. Los trabajos de carga no cuestan en BigQuery.
    """
    settings = settings or get_settings()
    cloud = cloud or get_cloud_settings()
    project = _require(cloud.bq_project, "DATOS_MX_BQ_PROJECT")
    client = client or _bigquery_client(project)

    published: dict[str, int] = {}
    con = duckdb.connect(str(settings.warehouse_path), read_only=True)
    try:
        tables = gold_tables(con)
        if not tables:
            raise RuntimeError("El esquema gold está vacío. Corre antes: datos-mx transformar")
        with tempfile.TemporaryDirectory(prefix="datos_mx_gold_") as folder:
            for table in tables:
                path = Path(folder) / f"{table}.parquet"
                rows = export_gold_table(con, table, path)
                destination = f"{project}.{cloud.bq_dataset}.{table}"
                loaded = _load_parquet(client, path, destination)
                if loaded != rows:
                    raise RuntimeError(
                        f"{destination}: BigQuery cargó {loaded} filas y DuckDB tiene {rows}"
                    )
                published[table] = rows
                log.info("BigQuery: %s con %d filas", destination, rows)
    finally:
        con.close()
    return published


def _load_parquet(client: Any, path: Path, destination: str) -> int:
    from google.cloud import bigquery

    config = bigquery.LoadJobConfig(
        source_format=bigquery.SourceFormat.PARQUET,
        write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE,
    )
    with path.open("rb") as file:
        job = client.load_table_from_file(file, destination, job_config=config)
    job.result()  # espera a que termine y lanza el error si falló
    return job.output_rows


STEPS = {
    "respaldar": sync_bronze_to_s3,
    "dashboard": publish_dashboard,
    "bigquery": publish_gold_to_bigquery,
}


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="datos-mx-nube", description=__doc__.split("\n")[0])
    parser.add_argument(
        "paso",
        choices=[*STEPS, "todo", "restaurar"],
        help="respaldar: bronze a S3. dashboard: página a S3. bigquery: gold a BigQuery. "
        "todo: los tres. restaurar: bronze de S3 a disco.",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    if args.paso == "restaurar":
        restore_bronze_from_s3()
        return
    for name in STEPS if args.paso == "todo" else [args.paso]:
        try:
            STEPS[name]()
        except NotConfiguredError as error:
            # Con "todo" se publica lo que esté configurado; un paso pedido
            # por nombre sí debe fallar si no puede correr.
            if args.paso != "todo":
                raise SystemExit(str(error)) from error
            log.warning("Se salta '%s': %s", name, error)


if __name__ == "__main__":
    main()
