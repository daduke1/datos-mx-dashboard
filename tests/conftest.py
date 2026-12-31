from __future__ import annotations

import json
from pathlib import Path

import pytest

from datos_mx.config import Settings

REPO = Path(__file__).resolve().parents[1]
SAMPLE = REPO / "tests" / "fixtures" / "banxico_muestra.json"
INEGI_SAMPLE = REPO / "tests" / "fixtures" / "inegi_muestra.json"


@pytest.fixture
def sample_body() -> dict:
    """Respuesta de ejemplo con la forma exacta del API (valores reales de Banxico)."""
    return json.loads(SAMPLE.read_text(encoding="utf-8"))


@pytest.fixture
def inegi_sample_body() -> dict:
    """Respuesta de ejemplo con la forma exacta del API del INEGI (valores reales)."""
    return json.loads(INEGI_SAMPLE.read_text(encoding="utf-8"))


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """Configuración que escribe los datos en una carpeta temporal."""
    return Settings(home=REPO, data_dir=tmp_path / "data", banxico_base_url="https://banxico.test")
