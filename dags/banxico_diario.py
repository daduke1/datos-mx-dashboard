"""DAG diario de Banxico y del INEGI: ingestar, transformar y exportar.

Las tareas son delgadas a propósito: solo llaman a las funciones de
``datos_mx.pipeline``. Airflow aporta el horario, los reintentos, el historial
de corridas y los backfills; la lógica se prueba sin Airflow.
"""

from __future__ import annotations

from datetime import timedelta

import pendulum
from airflow.sdk import Param, dag, task

MEXICO_CITY = "America/Mexico_City"


@dag(
    dag_id="banxico_diario",
    description="Indicadores de Banxico y del INEGI hacia DuckDB y el dashboard",
    # Banxico publica el FIX alrededor del mediodía, hora de la Ciudad de México.
    schedule="0 13 * * 1-5",
    start_date=pendulum.datetime(2026, 1, 1, tz=MEXICO_CITY),
    # No se crean corridas atrasadas al activar el DAG. Para cargar historia se
    # usa un backfill explícito (ver README).
    catchup=False,
    # DuckDB admite un solo proceso escribiendo a la vez: nunca dos corridas juntas.
    max_active_runs=1,
    default_args={"retries": 2, "retry_delay": timedelta(minutes=5)},
    params={
        "dias_atras": Param(
            45,
            type="integer",
            minimum=1,
            description="Cuántos días hacia atrás se vuelven a pedir en cada corrida",
        ),
    },
    tags=["banxico", "inegi", "diario"],
)
def banxico_diario():
    @task
    def ingestar(params: dict, logical_date: pendulum.DateTime | None = None) -> list[str]:
        from datos_mx import pipeline

        # La fecha lógica es el día que representa la corrida, no el momento en
        # que se ejecuta. Usarla (en vez de "hoy") hace que reintentar o
        # recargar una corrida vieja pida el mismo rango y reemplace los mismos
        # archivos. En una corrida manual puede venir vacía: entonces es hoy.
        run_date = (logical_date or pendulum.now()).in_timezone(MEXICO_CITY).date()
        start, end = pipeline.default_window(run_date, params["dias_atras"])
        paths = pipeline.ingest_banxico(start, end, ingestion_date=run_date)
        return [str(path) for path in paths]

    @task
    def ingestar_inegi(logical_date: pendulum.DateTime | None = None) -> list[str]:
        from datos_mx import pipeline

        # El API del INEGI no acepta rango de fechas: cada corrida baja las
        # series completas. La fecha lógica solo decide en qué carpeta de
        # bronze quedan, para que reintentar reemplace el mismo archivo.
        run_date = (logical_date or pendulum.now()).in_timezone(MEXICO_CITY).date()
        paths = pipeline.ingest_inegi(ingestion_date=run_date)
        return [str(path) for path in paths]

    @task
    def transformar() -> None:
        from datos_mx import pipeline

        # dbt build construye silver y gold y corre los tests. Si un test
        # falla, la tarea falla y el dashboard se queda con los datos anteriores.
        pipeline.run_dbt()

    @task
    def exportar() -> str:
        from datos_mx import pipeline

        return str(pipeline.export_dashboard_data())

    # Las dos ingestas no dependen entre sí y corren en paralelo (solo escriben
    # archivos). dbt espera a ambas porque es el único que escribe en DuckDB.
    [ingestar(), ingestar_inegi()] >> transformar() >> exportar()


banxico_diario()
