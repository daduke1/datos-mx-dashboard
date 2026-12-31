"""Tests de la ingesta a bronze y del pipeline completo con dbt."""

from __future__ import annotations

import json
import shutil
from datetime import date

import duckdb
import httpx
import pytest

from datos_mx import pipeline
from datos_mx.banxico import BanxicoClient
from datos_mx.inegi import InegiClient

START, END = date(2026, 11, 16), date(2026, 12, 31)


def client_returning(body: dict) -> BanxicoClient:
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=body))
    return BanxicoClient("t" * 64, base_url="https://banxico.test", transport=transport)


def bronze_files(settings) -> list:
    return sorted(settings.bronze_dir.rglob("*.json"))


def test_bronze_guarda_la_respuesta_sin_cambios(settings, sample_body):
    paths = pipeline.ingest_banxico(
        START, END, ingestion_date=END, client=client_returning(sample_body), settings=settings
    )

    assert [str(p.relative_to(settings.bronze_dir)) for p in paths] == [
        "banxico/series_datos/fecha_ingesta=2026-12-31/2026-11-16_2026-12-31_00.json"
    ]
    document = json.loads(paths[0].read_text(encoding="utf-8"))
    assert document["respuesta"] == sample_body
    assert document["metadata"]["desde"] == "2026-11-16"
    assert "SF43718" in document["metadata"]["series"]
    # El token nunca debe quedar escrito en disco.
    assert "t" * 64 not in paths[0].read_text(encoding="utf-8")


def test_reejecutar_la_misma_corrida_reemplaza_el_archivo(settings, sample_body):
    for _ in range(2):
        pipeline.ingest_banxico(
            START, END, ingestion_date=END, client=client_returning(sample_body), settings=settings
        )

    assert len(bronze_files(settings)) == 1
    assert not list(settings.bronze_dir.rglob("*.tmp"))


def test_pide_las_series_del_catalogo(settings):
    assert pipeline.read_series_ids(settings.series_catalog)[:2] == ["SF43718", "SF61745"]


def test_la_ventana_por_omision_cubre_45_dias():
    assert pipeline.default_window(date(2026, 12, 31)) == (date(2026, 11, 16), date(2026, 12, 31))


@pytest.mark.e2e
@pytest.mark.skipif(shutil.which("dbt") is None, reason="dbt no está instalado")
def test_pipeline_completo_es_idempotente_y_toma_la_version_mas_reciente(
    settings, sample_body, inegi_sample_body, monkeypatch
):
    # El JSON del dashboard va a la carpeta temporal para no pisar el del repositorio.
    monkeypatch.setattr(
        type(settings), "dashboard_data_dir", property(lambda self: self.data_dir / "dashboard")
    )

    def count_rows() -> int:
        con = duckdb.connect(str(settings.warehouse_path), read_only=True)
        try:
            return con.execute("select count(*) from gold.fct_series_economicas").fetchone()[0]
        finally:
            con.close()

    # Primera carga: toda la muestra.
    pipeline.load_sample(
        pipeline.get_settings().home / "tests/fixtures/banxico_muestra.json", settings=settings
    )
    pipeline.load_inegi_sample(
        pipeline.get_settings().home / "tests/fixtures/inegi_muestra.json", settings=settings
    )
    pipeline.run_dbt(settings=settings)
    rows = count_rows()
    assert rows > 2000

    # Segunda corrida, un día después: llega de nuevo el mismo rango, con una
    # corrección de Banxico al último dato del FIX.
    revised = json.loads(json.dumps(sample_body))
    fix = next(s for s in revised["bmx"]["series"] if s["idSerie"] == "SF43718")
    fix["datos"] = fix["datos"][-30:]
    fix["datos"][-1]["dato"] = "21.0000"
    revised["bmx"]["series"] = [fix]
    pipeline.ingest_banxico(
        START,
        date(2027, 1, 1),
        ingestion_date=date(2027, 1, 1),
        client=client_returning(revised),
        settings=settings,
    )
    # El INEGI también vuelve a llegar completo, con una revisión al último
    # trimestre del PIB (las cifras preliminares cambian seguido).
    inegi_revised = json.loads(json.dumps(inegi_sample_body))
    pib = next(s for s in inegi_revised["Series"] if s["INDICADOR"] == "735904")
    assert pib["OBSERVATIONS"][0]["TIME_PERIOD"] == "2026/03"  # llega del más reciente al más viejo
    pib["OBSERVATIONS"][0]["OBS_VALUE"] = "3.30000000000000000000"
    pipeline.ingest_inegi(
        ingestion_date=date(2027, 1, 1),
        client=InegiClient(
            "t" * 36,
            transport=httpx.MockTransport(lambda request: httpx.Response(200, json=inegi_revised)),
        ),
        settings=settings,
    )
    pipeline.run_dbt(settings=settings)

    # Mismas filas (nada se duplicó) y el valor corregido ganó.
    assert count_rows() == rows
    data = json.loads(pipeline.export_dashboard_data(settings=settings).read_text("utf-8"))
    fix_series = next(s for s in data["series"] if s["clave"] == "fix")
    assert fix_series["valores"][-1] == 21.0
    assert fix_series["fechas"] == sorted(fix_series["fechas"])
    assert len(fix_series["fechas"]) == len(set(fix_series["fechas"]))
    assert {i["clave"] for i in data["indicadores"]} >= {"fix", "tasa_objetivo", "inflacion_anual"}

    # INEGI: el tercer trimestre queda fechado el 1 de julio y gana la revisión.
    growth = next(s for s in data["series"] if s["clave"] == "pib_variacion_anual")
    assert (growth["fuente"], growth["frecuencia"]) == ("inegi", "trimestral")
    assert (growth["fechas"][-1], growth["valores"][-1]) == ("2026-07-01", 3.3)
    assert len(growth["fechas"]) == len(set(growth["fechas"]))
    assert set(data["fuentes"]) == {"banxico", "inegi"}
