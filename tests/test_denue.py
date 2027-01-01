"""Tests del DENUE: el cliente, bronze, la conversión y el cruce completo con dbt.

No tocan la red: httpx.MockTransport responde en lugar del INEGI.
"""

from __future__ import annotations

import base64
import csv
import io
import json
import zipfile
from datetime import date
from pathlib import Path

import duckdb
import httpx
import pytest

from datos_mx import comprasmx, denue, pipeline
from datos_mx.denue import DenueClient, DenueError

FIXTURES = Path(__file__).resolve().parent / "fixtures"
SAMPLE = FIXTURES / "denue"
HEADER = [
    "ID",
    "CLEE",
    "NOM_ESTAB",
    "RAZ_SOCIAL",
    "CODIGO_ACT",
    "NOMBRE_ACT",
    "PER_OCU",
    "COD_POSTAL",
    "CVE_ENT",
    "ENTIDAD",
    "CVE_MUN",
    "MUNICIPIO",
    "LOCALIDAD",
    "TELEFONO",
    "TIPOUNIECO",
    "LATITUD",
    "LONGITUD",
    "FECHA_ALTA",
]


def establishment(**values: str) -> dict[str, str]:
    base = {
        "ID": "1",
        "NOM_ESTAB": "PAPELERÍA EL LÁPIZ",
        "CODIGO_ACT": "465311",
        "NOMBRE_ACT": "Comercio al por menor de artículos de papelería",
        "PER_OCU": "0 a 5 personas",
        "COD_POSTAL": "76000",
        "CVE_ENT": "22",
        "ENTIDAD": "Querétaro",
        "CVE_MUN": "014",
        "MUNICIPIO": "Querétaro",
        "LOCALIDAD": "Santiago de Querétaro",
        "TIPOUNIECO": "Fijo",
        "LATITUD": "20.59",
        "LONGITUD": "-100.39",
        "FECHA_ALTA": "2019-11",
    }
    return base | values


def denue_zip(
    rows: list[dict[str, str]],
    *,
    edition: str = "11_2026",
    header: list[str] | None = None,
) -> bytes:
    """Un ZIP con la forma de la fuente: CSV en Latin-1, diccionario y metadatos."""
    header = header or HEADER
    lines = [",".join(f'"{column}"' for column in header)]
    for row in rows:
        cells = [row.get(column.upper(), "") for column in header]
        lines.append(",".join(f'"{cell}"' if cell else "" for cell in cells))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(
            "conjunto_de_datos/denue_inegi_46_.csv", ("\n".join(lines) + "\n").encode("latin-1")
        )
        archive.writestr("diccionario_de_datos/denue_diccionario_de_datos.csv", b"ID,ID\n")
        archive.writestr(
            "metadatos/metadatos_denue.txt",
            f"\ufeffIdentifier: MEX-INEGI\n\nTitle: Directorio (DENUE) {edition}\n".encode(),
        )
    return buffer.getvalue()


def catalog_entry(path: str, edition: str, formats: str = "csv|shp|") -> dict[str, str]:
    return {
        "titulo": "Otros|DENUE|Actividad económica|Comercio al por menor",
        "pathLogico": path,
        "formatos": formats,
        "anioInfo": f"|{edition}",
    }


CATALOG = [
    catalog_entry("/masiva/denue/denue_00_46", "11/2026"),
    catalog_entry("/masiva/denue/denue_00_93", "11/2026"),
    catalog_entry("/masiva/denue/2026_05/denue_00_46_0526", "05/2026"),
    catalog_entry("/masiva/denue/2015/denue_00_46_25022015", "2015"),
]


class Server:
    """El INEGI de mentiras: sirve un catálogo y los ZIP que se le den."""

    def __init__(self, files: dict[str, bytes | httpx.Response], catalog=CATALOG) -> None:
        self.files = files
        self.catalog = catalog
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.path == denue.CATALOG_PATH:
            return httpx.Response(200, json=self.catalog)
        answer = self.files.get(request.url.path.rsplit("/", 1)[-1])
        if answer is None:
            # Así responde el INEGI a una dirección que no existe.
            return httpx.Response(200, text="<!DOCTYPE html><html>INEGI</html>")
        return answer if isinstance(answer, httpx.Response) else httpx.Response(200, content=answer)

    def downloads(self) -> list[str]:
        return [r.url.path.rsplit("/", 1)[-1] for r in self.requests if r.method == "GET"]


def make_client(handler, **kwargs) -> tuple[DenueClient, list[float]]:
    waits: list[float] = []
    client = DenueClient(
        base_url="https://inegi.test",
        transport=httpx.MockTransport(handler),
        sleep=waits.append,
        **kwargs,
    )
    return client, waits


def current_edition_files() -> dict[str, bytes]:
    return {
        "denue_00_46_csv.zip": denue_zip(
            [
                establishment(ID="1"),
                establishment(ID="2", NOM_ESTAB="FARMACIA MAYPO", RAZ_SOCIAL="MAYPO SA DE CV"),
            ]
        ),
        "denue_00_93_csv.zip": denue_zip([establishment(ID="3", CODIGO_ACT="931210")]),
    }


# ---------- Ediciones y catálogo ----------


def test_la_edicion_se_ordena_como_texto():
    assert denue.parse_edition("|11/2026") == "2026-11"
    assert denue.parse_edition("11_2026") == "2026-11"
    assert denue.parse_edition("2026-11") == "2026-11"
    assert denue.parse_edition("|2015") == "2015-00"
    assert denue.parse_edition("sin fecha") is None
    assert sorted(["2026-11", "2015-00", "2026-05"])[-1] == "2026-11"


def test_el_catalogo_se_pide_por_post_y_solo_deja_los_csv():
    server = Server({}, catalog=[*CATALOG, catalog_entry("/masiva/denue/mapa", "11/2026", "shp|")])
    client, _ = make_client(server)

    files = client.catalog()

    request = server.requests[0]
    assert request.method == "POST"
    body = json.loads(request.content)
    assert base64.b64decode(body["titulo"]).decode() == "Otros|DENUE|Actividad económica|"
    assert [(file.edition, file.name) for file in files] == [
        ("2026-11", "denue_00_46_csv"),
        ("2026-11", "denue_00_93_csv"),
        ("2026-05", "denue_00_46_0526_csv"),
        ("2015-00", "denue_00_46_25022015_csv"),
    ]
    assert files[0].path == "/contenidos/masiva/denue/denue_00_46_csv.zip"
    assert files[0].title == "Comercio al por menor"


def test_un_catalogo_vacio_o_con_otra_forma_es_un_error_claro():
    client, _ = make_client(Server({}, catalog=[]))
    with pytest.raises(DenueError, match="sin archivos"):
        client.catalog()

    client, _ = make_client(Server({}, catalog={"error": "cambió"}))
    with pytest.raises(DenueError, match="ya no es una lista"):
        client.catalog()


# ---------- Descarga ----------


def test_una_pagina_html_con_http_200_no_es_un_zip(tmp_path):
    # El INEGI no responde 404: manda su página de inicio con HTTP 200.
    client, waits = make_client(Server({}))
    target = tmp_path / "x.zip"

    with pytest.raises(DenueError, match="no es un ZIP"):
        client.download("/contenidos/masiva/denue/no_existe_csv.zip", target)
    assert waits == []  # reintentar no lo arregla
    assert not target.exists()


def test_reintenta_errores_del_servidor_descargas_truncadas_y_zip_danados(tmp_path):
    body = denue_zip([establishment()])
    responses = [
        httpx.Response(503),
        httpx.Response(200, content=body[:100], headers={"Content-Length": str(len(body))}),
        # Completo según Content-Length, pero con el final pisado.
        httpx.Response(200, content=body[:-40] + b"\0" * 40),
        httpx.Response(200, content=body),
    ]
    client, waits = make_client(lambda request: responses.pop(0))
    target = tmp_path / "x.zip"

    download = client.download("/contenidos/masiva/denue/denue_00_46_csv.zip", target)

    assert waits == [1.0, 2.0, 4.0]
    assert target.read_bytes() == body
    assert download.size == len(body)


def test_se_rinde_tras_agotar_los_reintentos_y_no_deja_archivo(tmp_path):
    client, waits = make_client(lambda request: httpx.Response(500), max_retries=2)
    target = tmp_path / "x.zip"

    with pytest.raises(DenueError, match="HTTP 500"):
        client.download("/contenidos/masiva/denue/denue_00_46_csv.zip", target)
    assert waits == [1.0, 2.0]
    assert not target.exists()


# ---------- Bronze ----------


def bronze_files(settings) -> list[str]:
    folder = settings.bronze_dir / denue.DATASET
    return sorted(str(path.relative_to(folder)) for path in folder.rglob("*") if path.is_file())


def test_bronze_guarda_la_edicion_mas_reciente_una_sola_vez(settings):
    server = Server(current_edition_files())
    client, _ = make_client(server)

    written = denue.ingest_establishments(client=client, settings=settings)

    assert [path.name for path in written] == ["denue_00_46_csv.zip", "denue_00_93_csv.zip"]
    assert bronze_files(settings) == [
        "edicion=2026-11/_edicion.json",
        "edicion=2026-11/denue_00_46_csv.json",
        "edicion=2026-11/denue_00_46_csv.zip",
        "edicion=2026-11/denue_00_93_csv.json",
        "edicion=2026-11/denue_00_93_csv.zip",
    ]
    # El ZIP queda tal como llegó, y sus metadatos dicen de dónde salió.
    assert written[0].read_bytes() == server.files["denue_00_46_csv.zip"]
    metadata = json.loads(written[0].with_suffix(".json").read_text("utf-8"))
    assert metadata["edicion"] == "2026-11"
    assert metadata["url"] == "https://inegi.test/contenidos/masiva/denue/denue_00_46_csv.zip"
    assert metadata["bytes"] == len(server.files["denue_00_46_csv.zip"])
    assert denue.saved_editions(settings.bronze_dir) == ["2026-11"]

    # La siguiente corrida solo consulta el catálogo: no baja nada.
    server.requests.clear()
    assert denue.ingest_establishments(client=client, settings=settings) == []
    assert server.downloads() == []


def test_una_edicion_pasada_se_pide_por_nombre(settings):
    server = Server({"denue_00_46_0526_csv.zip": denue_zip([establishment()], edition="05_2026")})
    client, _ = make_client(server)

    written = denue.ingest_establishments("05/2026", client=client, settings=settings)

    assert [str(path.relative_to(settings.bronze_dir / denue.DATASET)) for path in written] == [
        "edicion=2026-05/denue_00_46_0526_csv.zip"
    ]
    with pytest.raises(DenueError, match="no está en el catálogo"):
        denue.ingest_establishments("2031-05", client=client, settings=settings)


def test_si_falla_a_medias_la_siguiente_corrida_retoma(settings):
    files = current_edition_files()
    server = Server({**files, "denue_00_93_csv.zip": httpx.Response(500)})
    client, _ = make_client(server, max_retries=1)

    with pytest.raises(DenueError):
        denue.ingest_establishments(client=client, settings=settings)
    # Sin marcador la edición no cuenta como guardada, y no quedan temporales.
    assert denue.saved_editions(settings.bronze_dir) == []
    assert not [name for name in bronze_files(settings) if name.endswith(".tmp")]
    assert denue.convert_to_parquet(settings=settings) == []

    server.files = files
    server.requests.clear()
    written = denue.ingest_establishments(client=client, settings=settings)

    assert [path.name for path in written] == ["denue_00_93_csv.zip"]
    assert server.downloads() == ["denue_00_93_csv.zip"]  # el primero no se volvió a bajar
    assert denue.saved_editions(settings.bronze_dir) == ["2026-11"]


def test_un_zip_de_otra_edicion_no_se_guarda(settings):
    # La dirección de la edición vigente no lleva fecha: si el INEGI publica una
    # edición nueva entre el catálogo y la descarga, el ZIP lo delata.
    files = current_edition_files()
    files["denue_00_93_csv.zip"] = denue_zip([establishment(ID="3")], edition="05_2027")
    client, _ = make_client(Server(files))

    with pytest.raises(DenueError, match="el ZIP es de la 2027-05"):
        denue.ingest_establishments(client=client, settings=settings)
    assert "edicion=2026-11/denue_00_93_csv.zip" not in bronze_files(settings)
    assert denue.saved_editions(settings.bronze_dir) == []


# ---------- Conversión ----------


def parquet_rows(settings, edition: str = "2026-11") -> list[dict]:
    pattern = settings.bronze_dir / denue.PARQUET_DATASET / f"edicion={edition}" / "*.parquet"
    cursor = duckdb.connect().execute(
        f"select * from read_parquet('{pattern}', hive_partitioning = false) order by id::int"
    )
    columns = [column[0] for column in cursor.description]
    return [dict(zip(columns, values, strict=True)) for values in cursor.fetchall()]


def test_parquet_conserva_filas_y_textos_con_columnas_en_minusculas(settings):
    client, _ = make_client(Server(current_edition_files()))
    denue.ingest_establishments(client=client, settings=settings)

    written = denue.convert_to_parquet(settings=settings)

    assert [path.name for path in written] == ["denue_00_46.parquet", "denue_00_93.parquet"]
    rows = parquet_rows(settings)
    assert [row["id"] for row in rows] == ["1", "2", "3"]  # todo entra como texto
    assert rows[0]["nom_estab"] == "PAPELERÍA EL LÁPIZ"  # Latin-1 bien leído
    assert rows[0]["entidad"] == "Querétaro"
    assert rows[0]["raz_social"] is None
    assert rows[1]["raz_social"] == "MAYPO SA DE CV"
    assert rows[0]["edicion"] == "2026-11"
    assert rows[0]["archivo"] == "denue_00_46_csv"
    # La carpeta de trabajo queda vacía.
    assert not list((settings.data_dir / "tmp").iterdir())

    # Repetir no reescribe nada; borrar un Parquet lo reconstruye desde el ZIP.
    assert denue.convert_to_parquet(settings=settings) == []
    written[1].unlink()
    assert denue.convert_to_parquet(settings=settings) == [written[1]]


def test_acepta_los_encabezados_de_ediciones_anteriores(settings):
    # Hasta 05/2026 los encabezados venían en minúsculas y con otras columnas.
    old_header = [column.lower() for column in HEADER if column != "CLEE"] + ["ageb", "manzana"]
    files = {
        "denue_00_46_0526_csv.zip": denue_zip(
            [establishment()], edition="05_2026", header=old_header
        )
    }
    client, _ = make_client(Server(files))
    denue.ingest_establishments("2026-05", client=client, settings=settings)

    denue.convert_to_parquet(settings=settings)

    (row,) = parquet_rows(settings, "2026-05")
    assert row["nom_estab"] == "PAPELERÍA EL LÁPIZ"
    assert "ageb" in row
    assert "clee" not in row


def test_si_falta_una_columna_necesaria_la_conversion_falla(settings):
    header = [column for column in HEADER if column != "RAZ_SOCIAL"]
    files = current_edition_files()
    files["denue_00_46_csv.zip"] = denue_zip([establishment()], header=header)
    client, _ = make_client(Server(files))
    denue.ingest_establishments(client=client, settings=settings)

    with pytest.raises(DenueError, match="Faltan: raz_social"):
        denue.convert_to_parquet(settings=settings)
    # dbt no lee una edición a medio convertir: falta el marcador.
    folder = settings.bronze_dir / denue.PARQUET_DATASET / "edicion=2026-11"
    assert not (folder / denue.EDITION_MARKER).exists()


# ---------- De punta a punta, con dbt ----------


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


def contracts_with_tricky_suppliers() -> bytes:
    """Un archivo de contratos de 2024 con proveedores hechos para engañar al cruce.

    Parte de un contrato real de la muestra y le cambia el proveedor. En el
    DENUE de la muestra existe "MOLINOS AZTECA SA DE CV".
    """
    # La muestra trae los mismos bytes inválidos que la fuente: se leen igual
    # que en la conversión.
    raw = (FIXTURES / "comprasmx" / "Contratos_ComprasMX_2026.csv").read_bytes()
    source = raw.decode("cp1252", "cp1252_o_latin1")
    reader = csv.reader(io.StringIO(source, newline=""))
    header = next(reader)
    template = next(row for row in reader if row[header.index("Moneda")] == "MXN")
    suppliers = [
        # Una persona física que se llama igual que una empresa del DENUE.
        ("C-TEST-1", "XAXX010101AB1", "MOLINOS AZTECA SA DE CV"),
        # Dos empresas con RFC distinto y la misma razón social.
        ("C-TEST-2", "AAA010101AA1", "Harinas, S.A. de C.V."),
        ("C-TEST-3", "BBB010101BB2", "HARINAS SA DE CV"),
    ]
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(header)
    for code, rfc, name in suppliers:
        row = list(template)
        row[header.index("Código del contrato")] = code
        row[header.index("rfc")] = rfc
        row[header.index("Proveedor o contratista")] = name
        row[header.index("Fecha de inicio del contrato")] = "15/06/2025"
        writer.writerow(row)
    return output.getvalue().encode("cp1252")


def test_pipeline_completo_cruza_empresas_y_deja_fuera_a_las_personas(settings, dashboard_in_tmp):
    pipeline.load_sample(FIXTURES / "banxico_muestra.json", settings=settings)
    pipeline.load_inegi_sample(FIXTURES / "inegi_muestra.json", settings=settings)
    comprasmx.load_sample(FIXTURES / "comprasmx", settings=settings)
    tricky = {"Contratos_CompraNet_2024": contracts_with_tricky_suppliers()}

    def handler(request: httpx.Request) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[-1].removesuffix(".csv")
        return httpx.Response(200, content=tricky[name])

    with comprasmx.ComprasMXClient(
        base_url="https://comprasmx.test", transport=httpx.MockTransport(handler)
    ) as client:
        comprasmx.ingest_contracts(
            [2024], ingestion_date=date(2026, 12, 31), client=client, settings=settings
        )
    comprasmx.convert_to_parquet(settings=settings)
    denue.load_sample(SAMPLE, settings=settings)
    pipeline.run_dbt(settings=settings)

    # La muestra completa llegó a silver, y gold la resume sin perder filas.
    assert query(settings, "select count(*) from silver.stg_denue__establecimientos") == [(412,)]
    assert query(
        settings,
        "select sum(establecimientos), sum(de_proveedores) "
        "from gold.rpt_establecimientos_por_entidad_sector",
    ) == query(
        settings,
        "select (select count(*) from silver.stg_denue__establecimientos), "
        "(select count(*) from gold.dim_establecimientos_proveedores)",
    )

    # El cruce encuentra empresas por las dos reglas.
    found = dict(
        query(
            settings,
            "select coincidencia_denue, count(*) from gold.dim_proveedores "
            "where en_denue group by 1",
        )
    )
    assert found["exacta"] > 50
    assert found["forma_juridica_incompleta"] >= 1
    (profile,) = query(
        settings,
        "select establecimientos_denue, entidad_denue, sector_denue, estrato_personal_denue "
        "from gold.dim_proveedores where nombre = 'MOLINOS AZTECA SA DE CV' "
        "and tipo_persona = 'moral'",
    )
    # Sus cuatro establecimientos de la muestra están en tres estados; el más
    # grande tiene de 11 a 30 personas.
    assert profile == (4, "Varias entidades", "31-33", "11 a 30 personas")

    # Privacidad: la persona física que se llama como una empresa no se cruza,
    # y ninguna persona física ni extranjero tiene datos del DENUE.
    assert query(
        settings,
        "select tipo_persona, en_denue, establecimientos_denue, sector_denue, entidad_denue "
        "from gold.dim_proveedores where proveedor_id = md5('XAXX010101AB1')",
    ) == [("fisica", False, 0, None, None)]
    assert query(
        settings,
        "select count(*) from gold.dim_proveedores where tipo_persona <> 'moral' and en_denue",
    ) == [(0,)]
    assert query(
        settings,
        "select count(*) from gold.dim_establecimientos_proveedores "
        "inner join gold.dim_proveedores using (proveedor_id) where tipo_persona <> 'moral'",
    ) == [(0,)]
    # Gold no guarda datos de contacto de nadie.
    columns = {
        name
        for (name,) in query(
            settings,
            "select column_name from information_schema.columns where table_schema = 'gold'",
        )
    }
    assert not columns & {"telefono", "correoelec", "correo", "www"}

    # Ambigüedad: varios RFC con la misma razón social no se cruzan con
    # ninguno. La muestra ya traía un "HARINAS SA DE CV", que sí está en el
    # DENUE; con los dos agregados son tres, y ninguno queda ligado.
    assert query(
        settings,
        "select en_denue from gold.dim_proveedores where nombre ilike 'harinas%' order by 1",
    ) == [(False,), (False,), (False,)]

    # El JSON del dashboard solo trae totales de empresas.
    path = denue.export_dashboard_data(settings=settings)
    text = path.read_text("utf-8")
    data = json.loads(text)
    assert "rfc" not in text.lower()
    names = [r[0] for r in query(settings, "select nombre from gold.dim_proveedores")]
    assert not [name for name in names if name in text]
    assert data["edicion"] == "2026-11"
    assert data["establecimientos"] == 412
    total = next(row for row in data["resumen"] if row["anio"] is None)
    assert 0 < total["empresas_en_denue"] < total["empresas"]
    assert total["empresas_en_denue"] == sum(found.values())
    assert 0 < total["importe_en_denue"] < total["importe_mxn_real"]
    assert sum(row["empresas"] for row in data["tamanos"]["todos"]) == total["empresas_en_denue"]
    assert [row["nombre"] for row in data["tamanos"]["todos"]][0] == "0 a 5 personas"
    assert "Varias entidades" in {row["nombre"] for row in data["entidades"]["todos"]}


def test_sin_denue_no_hay_archivo_y_nadie_aparece_cruzado(settings, dashboard_in_tmp):
    pipeline.load_sample(FIXTURES / "banxico_muestra.json", settings=settings)
    pipeline.load_inegi_sample(FIXTURES / "inegi_muestra.json", settings=settings)
    comprasmx.load_sample(FIXTURES / "comprasmx", settings=settings)
    pipeline.run_dbt(settings=settings)

    assert query(settings, "select count(*) from silver.stg_denue__establecimientos") == [(0,)]
    assert query(settings, "select count(*) from gold.dim_proveedores where en_denue") == [(0,)]
    assert denue.export_dashboard_data(settings=settings) is None
    assert comprasmx.export_dashboard_data(settings=settings) is not None
