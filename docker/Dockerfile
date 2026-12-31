# Imagen de Airflow con el proyecto instalado.
FROM apache/airflow:3.4.1-python3.12

# dbt va en su propio entorno virtual: Airflow fija versiones de muchas
# librerías y mezclar los dos en un solo entorno termina en conflictos.
RUN python -m venv /opt/airflow/dbt-venv \
    && /opt/airflow/dbt-venv/bin/pip install --no-cache-dir \
        "dbt-core~=1.12.0" "dbt-duckdb~=1.12.0"
ENV DBT_BIN=/opt/airflow/dbt-venv/bin/dbt

# El paquete datos_mx se instala respetando las versiones que fija Airflow.
COPY --chown=airflow:0 pyproject.toml README.md /opt/airflow/proyecto/
COPY --chown=airflow:0 src /opt/airflow/proyecto/src
# Instalación editable: el código de src/ que monta docker compose es el que corre.
# El extra "nube" trae boto3 y el cliente de BigQuery para publicar resultados.
RUN pip install --no-cache-dir -e "/opt/airflow/proyecto[nube]" \
    --constraint "https://raw.githubusercontent.com/apache/airflow/constraints-3.4.1/constraints-3.12.txt"

ENV DATOS_MX_HOME=/opt/airflow/proyecto \
    AIRFLOW__CORE__LOAD_EXAMPLES=False \
    AIRFLOW__CORE__DAGS_FOLDER=/opt/airflow/proyecto/dags
