"""Rutas y variables de entorno del proyecto, en un solo lugar.

Todo se puede cambiar con variables de entorno para que el mismo código corra
en tu máquina, en Docker (Airflow) y en GitHub Actions sin tocar nada.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

BANXICO_BASE_URL = "https://www.banxico.org.mx/SieAPIRest/service/v1"
INEGI_BASE_URL = "https://www.inegi.org.mx/app/api/indicadores/desarrolladores/jsonxml"


@dataclass(frozen=True)
class Settings:
    home: Path  # raíz del repositorio
    data_dir: Path  # datos generados (bronze y el archivo de DuckDB)
    banxico_base_url: str
    inegi_base_url: str = INEGI_BASE_URL

    @property
    def bronze_dir(self) -> Path:
        return self.data_dir / "bronze"

    @property
    def warehouse_path(self) -> Path:
        return self.data_dir / "warehouse.duckdb"

    @property
    def dbt_dir(self) -> Path:
        return self.home / "dbt"

    @property
    def series_catalog(self) -> Path:
        return self.dbt_dir / "seeds" / "series_banxico.csv"

    @property
    def inegi_catalog(self) -> Path:
        return self.dbt_dir / "seeds" / "series_inegi.csv"

    @property
    def dashboard_data_dir(self) -> Path:
        return self.home / "dashboard" / "data"


def get_settings() -> Settings:
    home = Path(os.environ.get("DATOS_MX_HOME", Path(__file__).resolve().parents[2]))
    data_dir = Path(os.environ.get("DATOS_MX_DATA_DIR", home / "data"))
    return Settings(
        home=home,
        data_dir=data_dir,
        banxico_base_url=os.environ.get("BANXICO_BASE_URL", BANXICO_BASE_URL),
        inegi_base_url=os.environ.get("INEGI_BASE_URL", INEGI_BASE_URL),
    )


def get_banxico_token() -> str:
    """Lee el token del entorno. Nunca se escribe en código ni en archivos versionados."""
    token = os.environ.get("BANXICO_TOKEN", "").strip()
    if not token:
        raise RuntimeError(
            "Falta la variable de entorno BANXICO_TOKEN. Genera tu token en "
            "https://www.banxico.org.mx/SieAPIRest/service/v1/token y guárdalo en .env"
        )
    return token


def get_inegi_token() -> str:
    """Lee el token del INEGI del entorno. Va en la dirección de cada consulta: no lo imprimas."""
    token = os.environ.get("INEGI_TOKEN", "").strip()
    if not token:
        raise RuntimeError(
            "Falta la variable de entorno INEGI_TOKEN. Solicita tu token en "
            "https://www.inegi.org.mx/servicios/api-indicadores/ y guárdalo en .env"
        )
    return token
