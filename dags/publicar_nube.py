"""DAG de publicación: respalda bronze en S3 y publica el dashboard y gold.

Va separado de los DAG de ingesta a propósito. Aquellos producen datos en el
disco de la máquina; este los copia hacia afuera. Si BigQuery o S3 fallan, la
ingesta no se entera, y una fuente nueva no tiene que saber nada de la nube.

Cada tarea se salta sola si su destino no está configurado, así que en tu
máquina este DAG no hace nada ni estorba.
"""

from __future__ import annotations

from datetime import timedelta

import pendulum
from airflow.exceptions import AirflowSkipException
from airflow.sdk import dag, task

MEXICO_CITY = "America/Mexico_City"


def _run(step):
    from datos_mx import nube

    try:
        return step()
    except nube.NotConfiguredError as error:
        raise AirflowSkipException(str(error)) from error


@dag(
    dag_id="publicar_nube",
    description="Respalda bronze en S3 y publica el dashboard y la capa gold en BigQuery",
    # Todos los días a las 14:30, cuando las ingestas del día ya terminaron y
    # antes de que la máquina se apague (ver docs/DESPLIEGUE.md).
    schedule="30 14 * * *",
    start_date=pendulum.datetime(2026, 1, 1, tz=MEXICO_CITY),
    catchup=False,
    max_active_runs=1,
    # Si dbt está escribiendo en DuckDB justo en ese momento, la lectura falla
    # por el candado del archivo. El reintento lo resuelve.
    default_args={"retries": 3, "retry_delay": timedelta(minutes=5)},
    tags=["nube", "diario"],
)
def publicar_nube():
    @task
    def respaldar_bronze() -> int:
        from datos_mx import nube

        return len(_run(nube.sync_bronze_to_s3))

    @task
    def publicar_dashboard() -> int:
        from datos_mx import nube

        return len(_run(nube.publish_dashboard))

    @task
    def publicar_bigquery() -> dict[str, int]:
        from datos_mx import nube

        return _run(nube.publish_gold_to_bigquery)

    # Sin dependencias entre sí: que falle un destino no detiene a los otros.
    respaldar_bronze()
    publicar_dashboard()
    publicar_bigquery()


publicar_nube()
