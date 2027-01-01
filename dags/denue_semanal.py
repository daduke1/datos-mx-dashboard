"""DAG semanal del DENUE: revisar si hay edición nueva, descargarla y convertirla.

El DENUE cambia dos veces al año, así que casi todas las corridas terminan en
segundos: una consulta al catálogo del INEGI y nada más. Cuando sale una edición
nueva, esa corrida baja los 25 archivos (unos 610 MB) y los convierte a Parquet.

Este DAG no corre dbt. Solo deja los archivos en bronze; la siguiente corrida
diaria de ``comprasmx_diario`` reconstruye silver y gold con la edición nueva y
exporta el cruce. Así no hay un tercer proceso compitiendo por escribir en
DuckDB, y el cruce se recalcula donde cambia a diario: con los contratos.
"""

from __future__ import annotations

from datetime import timedelta

import pendulum
from airflow.sdk import dag, task

MEXICO_CITY = "America/Mexico_City"


@dag(
    dag_id="denue_semanal",
    description="Establecimientos del DENUE (INEGI) hacia bronze, cuando hay edición nueva",
    # Los lunes de madrugada. El INEGI no avisa la fecha exacta de cada
    # edición; revisando cada semana, una edición nueva tarda a lo más siete
    # días en llegar.
    schedule="0 4 * * 1",
    start_date=pendulum.datetime(2026, 1, 1, tz=MEXICO_CITY),
    catchup=False,
    max_active_runs=1,
    default_args={"retries": 2, "retry_delay": timedelta(minutes=10)},
    tags=["denue", "semanal"],
)
def denue_semanal():
    @task
    def descargar() -> list[str]:
        from datos_mx import denue

        # No depende de la fecha lógica: siempre pide la edición más reciente.
        # Si ya está en bronze no baja nada, y si una corrida anterior quedó a
        # medias retoma con los archivos que faltan.
        return [str(path) for path in denue.ingest_establishments()]

    @task
    def convertir() -> list[str]:
        from datos_mx import denue

        # De ZIP en Latin-1 a Parquet en UTF-8, solo lo que falte.
        return [str(path) for path in denue.convert_to_parquet()]

    descargar() >> convertir()


denue_semanal()
