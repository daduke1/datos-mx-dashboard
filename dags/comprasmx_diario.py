"""DAG diario de ComprasMX: descargar, convertir, transformar y exportar.

Igual que el de Banxico, las tareas solo llaman funciones del paquete
``datos_mx``. La diferencia está en la fuente: ComprasMX no ofrece consultas
por fecha, publica una foto completa de cada año. Por eso aquí no hay ventana
de fechas ni backfill: cada corrida baja lo que la fuente tiene en ese momento,
y bronze solo guarda los archivos que cambiaron.
"""

from __future__ import annotations

from datetime import timedelta

import pendulum
from airflow.sdk import dag, task

MEXICO_CITY = "America/Mexico_City"


@dag(
    dag_id="comprasmx_diario",
    description="Contratos públicos de ComprasMX hacia DuckDB y el dashboard",
    # De madrugada: la fuente recibe publicaciones hasta la noche, y a esta
    # hora no coincide con el DAG de Banxico (13:00). Importa porque DuckDB
    # admite un solo proceso escribiendo a la vez.
    schedule="0 5 * * *",
    start_date=pendulum.datetime(2026, 1, 1, tz=MEXICO_CITY),
    catchup=False,
    max_active_runs=1,
    # Si coincide con otra corrida que tiene abierto el archivo de DuckDB,
    # dbt falla y el reintento lo resuelve.
    default_args={"retries": 2, "retry_delay": timedelta(minutes=10)},
    tags=["comprasmx", "diario"],
)
def comprasmx_diario():
    @task
    def descargar(logical_date: pendulum.DateTime | None = None) -> list[str]:
        from datos_mx import comprasmx

        # La fecha lógica solo decide en qué carpeta de bronze cae la descarga
        # y hasta qué año se piden archivos. Reintentar la misma corrida
        # reemplaza los mismos archivos.
        run_date = (logical_date or pendulum.now()).in_timezone(MEXICO_CITY).date()
        paths = comprasmx.ingest_contracts(ingestion_date=run_date)
        return [str(path) for path in paths]

    @task
    def convertir() -> list[str]:
        from datos_mx import comprasmx

        # De Windows-1252 a Parquet en UTF-8, solo los archivos que cambiaron.
        return [str(path) for path in comprasmx.convert_to_parquet()]

    @task
    def transformar() -> None:
        from datos_mx import pipeline

        pipeline.run_dbt()

    @task
    def exportar() -> list[str]:
        from datos_mx import comprasmx, denue

        # El cruce con el DENUE se exporta aquí y no en su propio DAG: cambia
        # cada día con los proveedores nuevos, mientras que el DENUE cambia dos
        # veces al año.
        paths = [comprasmx.export_dashboard_data(), denue.export_dashboard_data()]
        return [str(path) for path in paths if path]

    descargar() >> convertir() >> transformar() >> exportar()


comprasmx_diario()
