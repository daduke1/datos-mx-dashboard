"""Revisa que el DAG cargue y tenga la forma esperada. Solo corre si Airflow está instalado."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("airflow.sdk")

DAGS = Path(__file__).resolve().parents[1] / "dags"


def test_el_dag_carga_y_encadena_las_tres_tareas():
    from airflow.dag_processing.dagbag import DagBag

    bag = DagBag(dag_folder=str(DAGS))

    assert bag.import_errors == {}
    dag = bag.get_dag("banxico_diario")
    assert dag.catchup is False
    assert dag.max_active_runs == 1
    assert dag.get_task("ingestar").downstream_task_ids == {"transformar"}
    assert dag.get_task("ingestar_inegi").downstream_task_ids == {"transformar"}
    assert dag.get_task("transformar").downstream_task_ids == {"exportar"}


def test_el_dag_de_comprasmx_carga_y_encadena_sus_tareas():
    from airflow.dag_processing.dagbag import DagBag

    bag = DagBag(dag_folder=str(DAGS))

    assert bag.import_errors == {}
    dag = bag.get_dag("comprasmx_diario")
    assert dag.catchup is False
    assert dag.max_active_runs == 1
    assert dag.get_task("descargar").downstream_task_ids == {"convertir"}
    assert dag.get_task("convertir").downstream_task_ids == {"transformar"}
    assert dag.get_task("transformar").downstream_task_ids == {"exportar"}


def test_el_dag_del_denue_carga_y_no_corre_dbt():
    from airflow.dag_processing.dagbag import DagBag

    bag = DagBag(dag_folder=str(DAGS))

    assert bag.import_errors == {}
    dag = bag.get_dag("denue_semanal")
    assert dag.catchup is False
    assert dag.max_active_runs == 1
    # Solo deja archivos en bronze: dbt lo corre el DAG diario de ComprasMX.
    assert dag.task_ids == ["descargar", "convertir"]
    assert dag.get_task("descargar").downstream_task_ids == {"convertir"}
