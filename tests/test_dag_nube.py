"""Revisa que el DAG de publicación cargue. Solo corre si Airflow está instalado."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("airflow.sdk")

DAGS = Path(__file__).resolve().parents[1] / "dags"


def test_el_dag_de_publicacion_carga_con_tres_tareas_independientes():
    from airflow.dag_processing.dagbag import DagBag

    bag = DagBag(dag_folder=str(DAGS))

    assert bag.import_errors == {}
    dag = bag.get_dag("publicar_nube")
    assert dag.catchup is False
    assert set(dag.task_ids) == {"respaldar_bronze", "publicar_dashboard", "publicar_bigquery"}
    assert all(not task.upstream_task_ids for task in dag.tasks)
