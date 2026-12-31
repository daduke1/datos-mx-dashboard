"""Tests de la publicación en la nube, sin tocar AWS ni Google Cloud.

S3 y BigQuery se sustituyen por objetos en memoria que guardan lo que se les
sube. Lo que sí es real es DuckDB: las tablas gold se exportan a Parquet de
verdad y se vuelven a leer para revisar tipos y filas.
"""

from __future__ import annotations

import os
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import duckdb
import pytest

from datos_mx import nube
from datos_mx.config import Settings

CLOUD = nube.CloudSettings(
    s3_bucket="lago",
    s3_dashboard_bucket="sitio",
    bq_project="proyecto",
    bq_dataset="datos_mx_gold",
)
SIN_NUBE = nube.CloudSettings(None, None, None, "datos_mx_gold")


class FakeS3:
    """Lo mínimo de S3 que usa el módulo: listar, subir y bajar."""

    def __init__(self) -> None:
        self.objects: dict[tuple[str, str], dict] = {}
        self.uploads: list[str] = []

    def get_paginator(self, name: str):
        assert name == "list_objects_v2"
        return self

    def paginate(self, *, Bucket: str, Prefix: str):  # noqa: N803 - nombres de boto3
        contents = [
            {"Key": key, "Size": len(item["body"]), "LastModified": item["modified"]}
            for (bucket, key), item in sorted(self.objects.items())
            if bucket == Bucket and key.startswith(Prefix)
        ]
        # Dos páginas, para comprobar que se recorren todas.
        half = len(contents) // 2
        yield {"Contents": contents[:half]} if half else {}
        yield {"Contents": contents[half:]}

    def upload_file(self, filename: str, bucket: str, key: str, ExtraArgs=None):  # noqa: N803
        self.objects[(bucket, key)] = {
            "body": Path(filename).read_bytes(),
            "modified": datetime.now(UTC),
            "extra": ExtraArgs or {},
        }
        self.uploads.append(key)

    def download_file(self, bucket: str, key: str, filename: str):
        Path(filename).write_bytes(self.objects[(bucket, key)]["body"])


class FakeBigQuery:
    """Guarda cada carga y la lee con DuckDB, como haría BigQuery con el Parquet."""

    def __init__(self, lose_rows: int = 0) -> None:
        self.tables: dict[str, list[tuple]] = {}
        self.schemas: dict[str, dict[str, str]] = {}
        self.configs: list = []
        self.lose_rows = lose_rows

    def load_table_from_file(self, file, destination: str, job_config=None):
        copy = Path(file.name)
        con = duckdb.connect()
        rows = con.execute("select * from read_parquet(?)", [str(copy)]).fetchall()
        described = con.execute("describe select * from read_parquet(?)", [str(copy)]).fetchall()
        con.close()
        self.tables[destination] = rows  # WRITE_TRUNCATE: reemplaza, no agrega
        self.schemas[destination] = {name: kind for name, kind, *_ in described}
        self.configs.append(job_config)
        return SimpleNamespace(result=lambda: None, output_rows=len(rows) - self.lose_rows)


def _write_bronze(settings: Settings, name: str, text: str) -> Path:
    path = settings.bronze_dir / "banxico" / "series_datos" / "fecha_ingesta=2026-12-31" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _make_warehouse(settings: Settings) -> None:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(settings.warehouse_path))
    con.execute("create schema gold")
    con.execute("create schema silver")
    con.execute(
        "create table gold.fct_ejemplo as select * from (values "
        "('SF1', date '2026-12-30', 17.5::double, timestamp '2026-12-31 19:00:00'), "
        "('SF1', date '2026-12-31', 17.6::double, timestamp '2026-12-31 19:00:00')"
        ") as t(serie_id, fecha, valor, ingerido_en)"
    )
    con.execute("create table gold.dim_ejemplo as select 'SF1' as serie_id, 'Tipo de cambio' as n")
    con.execute("create table silver.no_se_publica as select 1 as x")
    con.execute("create view gold.vista as select 1 as x")
    con.close()


# --- Bronze en S3 ---------------------------------------------------------


def test_respaldar_sube_lo_nuevo_y_repetirlo_no_sube_nada(settings: Settings):
    client = FakeS3()
    _write_bronze(settings, "a.json", "{}")
    _write_bronze(settings, "b.json", '{"x": 1}')
    _write_bronze(settings, "a_medias.json.tmp", "{")

    first = nube.sync_bronze_to_s3(settings=settings, cloud=CLOUD, client=client)
    second = nube.sync_bronze_to_s3(settings=settings, cloud=CLOUD, client=client)

    assert first == [
        "bronze/banxico/series_datos/fecha_ingesta=2026-12-31/a.json",
        "bronze/banxico/series_datos/fecha_ingesta=2026-12-31/b.json",
    ]
    assert second == []
    assert all(bucket == "lago" for bucket, _ in client.objects)


def test_respaldar_vuelve_a_subir_un_archivo_que_cambio(settings: Settings):
    client = FakeS3()
    path = _write_bronze(settings, "a.json", '{"dato": 1}')
    nube.sync_bronze_to_s3(settings=settings, cloud=CLOUD, client=client)

    # Mismo tamaño, contenido corregido y fecha posterior a la copia en S3.
    path.write_text('{"dato": 2}', encoding="utf-8")
    later = (datetime.now(UTC) + timedelta(minutes=5)).timestamp()
    os.utime(path, (later, later))

    again = nube.sync_bronze_to_s3(settings=settings, cloud=CLOUD, client=client)

    assert len(again) == 1
    assert client.objects[("lago", again[0])]["body"] == b'{"dato": 2}'


def test_restaurar_baja_solo_lo_que_falta(settings: Settings):
    client = FakeS3()
    kept = _write_bronze(settings, "a.json", "{}")
    lost = _write_bronze(settings, "b.json", '{"x": 1}')
    nube.sync_bronze_to_s3(settings=settings, cloud=CLOUD, client=client)
    lost.unlink()

    restored = nube.restore_bronze_from_s3(settings=settings, cloud=CLOUD, client=client)

    assert restored == [lost]
    assert lost.read_text(encoding="utf-8") == '{"x": 1}'
    assert kept.exists()
    assert not list(settings.bronze_dir.rglob("*.tmp"))


# --- Dashboard ------------------------------------------------------------


def test_dashboard_se_sube_con_tipo_de_contenido_y_cache_corta(settings: Settings, tmp_path: Path):
    home = tmp_path / "repo"
    shutil.copytree(settings.home / "dashboard", home / "dashboard", ignore=lambda *_: ["data"])
    local = Settings(home=home, data_dir=settings.data_dir, banxico_base_url="https://x.test")
    local.dashboard_data_dir.mkdir(parents=True)
    (local.dashboard_data_dir / "datos.json").write_text('{"series": []}', encoding="utf-8")
    client = FakeS3()

    keys = nube.publish_dashboard(settings=local, cloud=CLOUD, client=client)

    assert {"index.html", "app.js", "estilo.css", "data/datos.json"} <= set(keys)
    html = client.objects[("sitio", "index.html")]["extra"]
    datos = client.objects[("sitio", "data/datos.json")]["extra"]
    assert html["ContentType"] == "text/html; charset=utf-8"
    assert datos["ContentType"] == "application/json; charset=utf-8"
    assert datos["CacheControl"] == "public, max-age=300"


def test_dashboard_sin_exportar_falla_con_mensaje_claro(settings: Settings, tmp_path: Path):
    local = Settings(home=tmp_path, data_dir=settings.data_dir, banxico_base_url="https://x.test")
    with pytest.raises(RuntimeError, match="datos-mx exportar"):
        nube.publish_dashboard(settings=local, cloud=CLOUD, client=FakeS3())


# --- Gold en BigQuery -----------------------------------------------------


def test_bigquery_publica_todas_las_tablas_gold_y_solo_esas(settings: Settings):
    _make_warehouse(settings)
    client = FakeBigQuery()

    published = nube.publish_gold_to_bigquery(settings=settings, cloud=CLOUD, client=client)

    assert published == {"dim_ejemplo": 1, "fct_ejemplo": 2}
    assert set(client.tables) == {
        "proyecto.datos_mx_gold.dim_ejemplo",
        "proyecto.datos_mx_gold.fct_ejemplo",
    }
    schema = client.schemas["proyecto.datos_mx_gold.fct_ejemplo"]
    assert schema["fecha"] == "DATE"
    assert schema["valor"] == "DOUBLE"
    # Con zona horaria en el Parquet, BigQuery lo carga como TIMESTAMP.
    assert schema["ingerido_en"] == "TIMESTAMP WITH TIME ZONE"
    assert all(config.write_disposition == "WRITE_TRUNCATE" for config in client.configs)
    assert all(config.source_format == "PARQUET" for config in client.configs)


def test_bigquery_repetir_la_publicacion_no_duplica(settings: Settings):
    _make_warehouse(settings)
    client = FakeBigQuery()

    nube.publish_gold_to_bigquery(settings=settings, cloud=CLOUD, client=client)
    nube.publish_gold_to_bigquery(settings=settings, cloud=CLOUD, client=client)

    assert len(client.tables["proyecto.datos_mx_gold.fct_ejemplo"]) == 2


def test_bigquery_falla_si_no_cuadran_las_filas(settings: Settings):
    _make_warehouse(settings)
    with pytest.raises(RuntimeError, match="BigQuery cargó"):
        nube.publish_gold_to_bigquery(
            settings=settings, cloud=CLOUD, client=FakeBigQuery(lose_rows=1)
        )


# --- Configuración --------------------------------------------------------


@pytest.mark.parametrize(
    ("step", "variable"),
    [
        (nube.sync_bronze_to_s3, "DATOS_MX_S3_BUCKET"),
        (nube.restore_bronze_from_s3, "DATOS_MX_S3_BUCKET"),
        (nube.publish_dashboard, "DATOS_MX_S3_DASHBOARD_BUCKET"),
        (nube.publish_gold_to_bigquery, "DATOS_MX_BQ_PROJECT"),
    ],
)
def test_un_paso_sin_configurar_dice_que_variable_falta(settings: Settings, step, variable):
    with pytest.raises(nube.NotConfiguredError, match=variable):
        step(settings=settings, cloud=SIN_NUBE, client=object())


def test_todo_se_salta_lo_que_no_esta_configurado(monkeypatch):
    for variable in ("DATOS_MX_S3_BUCKET", "DATOS_MX_S3_DASHBOARD_BUCKET", "DATOS_MX_BQ_PROJECT"):
        monkeypatch.delenv(variable, raising=False)

    nube.main(["todo"])  # no lanza error

    with pytest.raises(SystemExit, match="DATOS_MX_BQ_PROJECT"):
        nube.main(["bigquery"])


def test_la_configuracion_sale_del_entorno(monkeypatch):
    monkeypatch.setenv("DATOS_MX_S3_BUCKET", " lago ")
    monkeypatch.setenv("DATOS_MX_S3_DASHBOARD_BUCKET", "")
    monkeypatch.setenv("DATOS_MX_BQ_PROJECT", "proyecto")
    monkeypatch.delenv("DATOS_MX_BQ_DATASET", raising=False)

    cloud = nube.get_cloud_settings()

    assert cloud == nube.CloudSettings("lago", None, "proyecto", "datos_mx_gold")
