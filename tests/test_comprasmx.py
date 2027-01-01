"""Tests de ComprasMX: el cliente, bronze, la conversión y el pipeline completo con dbt.

No tocan la red: httpx.MockTransport responde en lugar del servidor.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import shutil
from datetime import date
from pathlib import Path

import duckdb
import httpx
import pytest

from datos_mx import comprasmx, pipeline
from datos_mx.comprasmx import ComprasMXClient, ComprasMXError

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "comprasmx"
SAMPLE = FIXTURES.parent / "banxico_muestra.json"
INEGI_SAMPLE = FIXTURES.parent / "inegi_muestra.json"
HEADER = ",".join(source for source, _ in comprasmx.COLUMNS)
MISSING = {"success": False, "error": "Archivo no localizado."}


def row(**values: str) -> str:
    """Una fila con el formato de la fuente; lo que no se indique va vacío."""
    names = [name for _, name in comprasmx.COLUMNS]
    assert set(values) <= set(names)
    cells = [values.get(name, "") for name in names]
    return ",".join('"' + cell.replace('"', '""') + '"' if cell else "" for cell in cells)


def csv_bytes(*rows: str) -> bytes:
    return ("\n".join([HEADER, *rows]) + "\n").encode("cp1252")


def make_client(handler, **kwargs) -> tuple[ComprasMXClient, list[float]]:
    waits: list[float] = []
    client = ComprasMXClient(
        base_url="https://comprasmx.test",
        transport=httpx.MockTransport(handler),
        sleep=waits.append,
        **kwargs,
    )
    return client, waits


def serving(files: dict[str, bytes]):
    def handler(request: httpx.Request) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[-1].removesuffix(".csv")
        if name not in files:
            return httpx.Response(400, json=MISSING)
        return httpx.Response(200, content=files[name])

    return handler


# ---------- Cliente ----------


def test_el_nombre_del_archivo_cambia_de_plataforma_en_2025():
    assert comprasmx.file_name(2024) == "Contratos_CompraNet_2024"
    assert comprasmx.file_name(2025) == "Contratos_ComprasMX_2025"
    assert comprasmx.default_years(date(2027, 1, 2)) == list(range(2020, 2028))


def test_descarga_comprimida_con_el_sha256_del_original(tmp_path):
    body = csv_bytes(row(codigo_contrato="C-1", rfc="ABC010101AB1"))
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, content=body)

    client, _ = make_client(handler)
    target = tmp_path / "archivo.csv.gz"
    download = client.download("Contratos_ComprasMX_2026", target)

    assert requests[0].method == "GET"
    assert requests[0].url.path.endswith("/expedientes/obtener/Contratos_ComprasMX_2026.csv")
    assert gzip.decompress(target.read_bytes()) == body
    assert download.size == len(body)
    assert download.sha256 == hashlib.sha256(body).hexdigest()


def test_un_archivo_que_aun_no_existe_no_es_un_error(tmp_path):
    # La fuente responde 400 (no 404) cuando el archivo del año todavía no se publica.
    client, waits = make_client(lambda request: httpx.Response(400, json=MISSING))

    assert client.download("Contratos_ComprasMX_2027", tmp_path / "x.csv.gz") is None
    assert waits == []


def test_reintenta_errores_del_servidor_y_descargas_truncadas(tmp_path):
    body = csv_bytes(row(codigo_contrato="C-1"))
    responses = [
        httpx.Response(503),
        # Content-Length promete más bytes de los que llegan: conexión cortada.
        httpx.Response(200, content=body[:10], headers={"Content-Length": str(len(body))}),
        httpx.Response(200, content=body),
    ]
    client, waits = make_client(lambda request: responses.pop(0))
    target = tmp_path / "x.csv.gz"

    download = client.download("Contratos_ComprasMX_2026", target)

    assert waits == [1.0, 2.0]
    assert download.size == len(body)
    assert gzip.decompress(target.read_bytes()) == body


def test_se_rinde_tras_agotar_los_reintentos_y_no_deja_archivo(tmp_path):
    client, waits = make_client(lambda request: httpx.Response(500), max_retries=2)
    target = tmp_path / "x.csv.gz"

    with pytest.raises(ComprasMXError, match="HTTP 500"):
        client.download("Contratos_ComprasMX_2026", target)
    assert waits == [1.0, 2.0]
    assert not target.exists()


def test_otros_errores_4xx_fallan_de_inmediato(tmp_path):
    client, waits = make_client(lambda request: httpx.Response(403))

    with pytest.raises(ComprasMXError, match="HTTP 403"):
        client.download("Contratos_ComprasMX_2026", tmp_path / "x.csv.gz")
    assert waits == []


# ---------- Bronze ----------


def bronze_files(settings) -> list[str]:
    folder = settings.bronze_dir / comprasmx.DATASET
    return sorted(str(path.relative_to(folder)) for path in folder.rglob("*.csv.gz"))


def test_bronze_guarda_el_original_y_solo_cuando_cambia(settings):
    first = csv_bytes(row(codigo_contrato="C-1", rfc="ABC010101AB1"))
    files = {"Contratos_ComprasMX_2026": first}

    def ingest(day: date) -> list:
        client, _ = make_client(serving(files))
        return comprasmx.ingest_contracts(
            [2026, 2027], ingestion_date=day, client=client, settings=settings
        )

    # Primera corrida: se guarda 2026; 2027 todavía no existe y no pasa nada.
    written = ingest(date(2026, 12, 30))
    assert bronze_files(settings) == ["fecha_ingesta=2026-12-30/Contratos_ComprasMX_2026.csv.gz"]
    assert gzip.decompress(written[0].read_bytes()) == first
    metadata = json.loads(written[0].with_name("Contratos_ComprasMX_2026.json").read_text())
    assert metadata["bytes"] == len(first)
    assert metadata["fecha_ingesta"] == "2026-12-30"

    # Reejecutar la misma corrida, y correr al día siguiente sin cambios en la
    # fuente, no escribe nada nuevo.
    assert ingest(date(2026, 12, 30)) == []
    assert ingest(date(2026, 12, 31)) == []
    assert len(bronze_files(settings)) == 1

    # Cuando la fuente cambia, la versión nueva queda en la carpeta de su día.
    files["Contratos_ComprasMX_2026"] = csv_bytes(
        row(codigo_contrato="C-1", rfc="ABC010101AB1"),
        row(codigo_contrato="C-2", rfc="ABC010101AB1"),
    )
    ingest(date(2027, 1, 1))
    assert bronze_files(settings) == [
        "fecha_ingesta=2026-12-30/Contratos_ComprasMX_2026.csv.gz",
        "fecha_ingesta=2027-01-01/Contratos_ComprasMX_2026.csv.gz",
    ]
    assert not list(settings.bronze_dir.rglob("*.tmp"))


# ---------- Conversión ----------


def parquet_rows(settings) -> list[dict]:
    pattern = settings.bronze_dir / comprasmx.PARQUET_DATASET / "*.parquet"
    cursor = duckdb.connect().execute(f"select * from '{pattern}' order by codigo_contrato")
    columns = [column[0] for column in cursor.description]
    return [dict(zip(columns, values, strict=True)) for values in cursor.fetchall()]


def test_la_conversion_respeta_acentos_bytes_invalidos_y_saltos_de_linea(settings):
    body = csv_bytes(
        row(codigo_contrato="C-1", titulo_contrato="ADQUISICIÓN DE AZÚCAR, 10 “SACOS”"),
        row(codigo_contrato="C-2", titulo_contrato="RENGLÓN UNO\nRENGLÓN DOS", moneda="MXN"),
        row(codigo_contrato="C-3", titulo_contrato="EST\x00NDAR", moneda_formalizado="USD"),
        # 0x81 no existe en Windows-1252: la fuente lo trae en texto mal convertido.
    ).replace(b"\x00", b"\xc3\x81")
    client, _ = make_client(serving({"Contratos_ComprasMX_2026": body}))
    comprasmx.ingest_contracts(
        [2026], ingestion_date=date(2026, 12, 31), client=client, settings=settings
    )

    written = comprasmx.convert_to_parquet(settings=settings)
    rows = parquet_rows(settings)

    assert [path.name for path in written] == ["Contratos_ComprasMX_2026.parquet"]
    assert [r["titulo_contrato"] for r in rows] == [
        "ADQUISICIÓN DE AZÚCAR, 10 “SACOS”",
        "RENGLÓN UNO\nRENGLÓN DOS",
        "ESTÃ\x81NDAR",
    ]
    # Las dos columnas "Moneda" de la fuente quedan con nombres distintos.
    assert (rows[1]["moneda"], rows[2]["moneda_formalizado"]) == ("MXN", "USD")
    assert rows[0]["archivo"] == "Contratos_ComprasMX_2026"
    assert str(rows[0]["fecha_ingesta"]) == "2026-12-31"
    # Sin cambios en bronze, convertir otra vez no hace nada.
    assert comprasmx.convert_to_parquet(settings=settings) == []


def test_falla_si_la_fuente_cambia_sus_columnas(settings):
    body = csv_bytes(row(codigo_contrato="C-1")).replace(b"Importe DRC", b"Importe")
    client, _ = make_client(serving({"Contratos_ComprasMX_2026": body}))
    comprasmx.ingest_contracts(
        [2026], ingestion_date=date(2026, 12, 31), client=client, settings=settings
    )

    with pytest.raises(ComprasMXError, match="cambió de columnas.*Importe DRC"):
        comprasmx.convert_to_parquet(settings=settings)


# ---------- Pipeline completo ----------


@pytest.fixture
def dashboard_in_tmp(settings, monkeypatch):
    # El JSON del dashboard va a la carpeta temporal para no pisar el del repositorio.
    monkeypatch.setattr(
        type(settings), "dashboard_data_dir", property(lambda self: self.data_dir / "dashboard")
    )


def query(settings, sql: str) -> list[tuple]:
    con = duckdb.connect(str(settings.warehouse_path), read_only=True)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


@pytest.mark.e2e
@pytest.mark.skipif(shutil.which("dbt") is None, reason="dbt no está instalado")
def test_sin_contratos_el_resto_del_proyecto_se_construye(settings, dashboard_in_tmp):
    pipeline.load_sample(SAMPLE, settings=settings)
    pipeline.load_inegi_sample(INEGI_SAMPLE, settings=settings)
    pipeline.run_dbt(settings=settings)

    assert query(settings, "select count(*) from gold.fct_contratos") == [(0,)]
    assert comprasmx.export_dashboard_data(settings=settings) is None


@pytest.mark.e2e
@pytest.mark.skipif(shutil.which("dbt") is None, reason="dbt no está instalado")
def test_pipeline_completo_convierte_deflacta_y_protege_los_rfc(settings, dashboard_in_tmp):
    pipeline.load_sample(SAMPLE, settings=settings)
    pipeline.load_inegi_sample(INEGI_SAMPLE, settings=settings)
    comprasmx.load_sample(FIXTURES, settings=settings)
    pipeline.run_dbt(settings=settings)

    # La muestra trae 304 filas con 2 repetidas: quedan 302 contratos.
    assert query(settings, "select count(*) from gold.fct_contratos") == [(302,)]

    # Pesos: igual al importe. Dólares: por el FIX de ese día o del hábil anterior.
    usd = query(
        settings,
        """
        select importe, tipo_cambio_fix, importe_mxn, fecha_inicio - fecha_fix
        from gold.fct_contratos where moneda = 'USD'
        """,
    )
    assert len(usd) >= 4
    for importe, fix, importe_mxn, days in usd:
        assert 15 < fix < 25
        assert importe_mxn == pytest.approx(importe * fix)
        assert 0 <= days <= 10
    # Las monedas que el FIX no cubre quedan sin convertir, no convertidas mal.
    assert query(
        settings,
        "select count(*), count(importe_mxn) from gold.fct_contratos where moneda = 'EUR'",
    ) == [(4, 0)]

    # Pesos constantes: un contrato de un mes con INPC menor al del mes base vale más.
    (below, wrong) = query(
        settings,
        """
        select
            count(*) filter (inpc < inpc_base),
            count(*) filter (inpc < inpc_base and importe_mxn_real <= importe_mxn)
        from gold.fct_contratos where importe_mxn > 0
        """,
    )[0]
    assert below > 100
    assert wrong == 0

    # Privacidad: gold no tiene RFC de personas físicas y el JSON no tiene ningún RFC.
    assert query(
        settings,
        "select count(*), count(rfc) from gold.dim_proveedores where tipo_persona = 'fisica'",
    ) == [(71, 0)]
    path = comprasmx.export_dashboard_data(settings=settings)
    text = path.read_text("utf-8")
    data = json.loads(text)
    assert "rfc" not in text.lower()
    assert "PERSONA FÍSICA" not in text
    silver_rfcs = [r[0] for r in query(settings, "select rfc from silver.stg_comprasmx__contratos")]
    assert not [rfc for rfc in silver_rfcs if rfc in text]

    total = next(r for r in data["resumen"] if r["anio"] is None)
    assert total["contratos"] == 302
    assert total["contratos_sin_convertir"] == 4
    assert data["anios"] == [2025, 2026]
    assert len(data["instituciones"]["todos"]) == comprasmx.TOP
    assert {r["grupo_procedimiento"] for r in data["mensual"]} >= {
        "Licitación pública",
        "Adjudicación directa",
    }

    # Idempotencia: llega una versión nueva del archivo 2026 con un contrato
    # corregido. No se duplica nada y gana el importe nuevo.
    name = "Contratos_ComprasMX_2026"
    original = (FIXTURES / f"{name}.csv").read_bytes()
    ((code,),) = query(
        settings,
        "select codigo_contrato from gold.fct_contratos "
        "where anio = 2026 and moneda = 'MXN' and importe > 1000 order by codigo_contrato limit 1",
    )
    lines = original.split(b"\n")
    index = next(i for i, line in enumerate(lines) if code.encode() in line)
    as_published = next(r for r in parquet_rows(settings) if r["codigo_contrato"] == code)
    old = b"," + as_published["importe_drc"].encode() + b",MXN,"
    assert old in lines[index]
    lines[index] = lines[index].replace(old, b",123456.78,MXN,", 1)
    client, _ = make_client(serving({name: b"\n".join(lines)}))
    comprasmx.ingest_contracts(
        [2026], ingestion_date=date(2027, 1, 1), client=client, settings=settings
    )
    comprasmx.convert_to_parquet(settings=settings)
    pipeline.run_dbt(settings=settings)

    assert query(settings, "select count(*) from gold.fct_contratos") == [(302,)]
    assert query(
        settings, f"select importe from gold.fct_contratos where codigo_contrato = '{code}'"
    ) == [(123456.78,)]
