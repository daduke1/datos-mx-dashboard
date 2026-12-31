"""Tests del script que arma la configuración de la máquina desde Parameter Store."""

from __future__ import annotations

import importlib.util
import io
import json
import stat
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "infra" / "servidor" / "parametros.py"
spec = importlib.util.spec_from_file_location("parametros", SCRIPT)
parametros = importlib.util.module_from_spec(spec)
spec.loader.exec_module(parametros)

SECRETO = "token-que-no-debe-verse"


def _parameters(**values: str) -> list[dict]:
    return [{"Name": name, "Value": value} for name, value in values.items()]


def test_separa_variables_y_archivos_e_ignora_lo_demas():
    env, files = parametros.split_parameters(
        _parameters(
            **{
                "/datos-mx/env/BANXICO_TOKEN": SECRETO,
                "/datos-mx/env/DATOS_MX_S3_BUCKET": "lago",
                "/datos-mx/archivos/gcp-credenciales.json": '{"type": "external_account"}',
                "/datos-mx/otra/cosa": "x",
            }
        ),
        "/datos-mx/",
    )

    assert env == {"BANXICO_TOKEN": SECRETO, "DATOS_MX_S3_BUCKET": "lago"}
    assert files == {"gcp-credenciales.json": '{"type": "external_account"}'}


@pytest.mark.parametrize(
    "name",
    [
        "/datos-mx/env/minusculas",
        "/datos-mx/env/CON ESPACIO",
        "/datos-mx/env/A/B",
        "/datos-mx/archivos/../escapa",
        "/datos-mx/archivos/sub/carpeta",
        "/datos-mx/archivos/.oculto",
    ],
)
def test_rechaza_nombres_que_no_son_seguros(name: str):
    with pytest.raises(ValueError, match="no válido"):
        parametros.split_parameters(_parameters(**{name: "x"}), "/datos-mx")


def test_un_valor_con_salto_de_linea_falla_sin_mostrar_el_valor():
    # Un salto de línea colaría una variable extra en el archivo de entorno.
    with pytest.raises(ValueError) as error:
        parametros.split_parameters(
            _parameters(**{"/datos-mx/env/TOKEN": f"{SECRETO}\nOTRA=1"}), "/datos-mx"
        )
    assert SECRETO not in str(error.value)


def test_escribe_archivos_privados_y_no_imprime_valores(tmp_path: Path, monkeypatch, capsys):
    response = {
        "Parameters": _parameters(
            **{
                "/datos-mx/env/BANXICO_TOKEN": SECRETO,
                "/datos-mx/env/AWS_DEFAULT_REGION": "us-east-2",
                "/datos-mx/archivos/gcp-credenciales.json": "{}",
            }
        )
    }
    env_file = tmp_path / "datos-mx.env"
    folder = tmp_path / "secretos"

    args = ["--prefijo", "/datos-mx", "--env", str(env_file), "--archivos", str(folder)]
    for _ in range(2):  # repetirlo deja lo mismo
        monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(response)))
        parametros.main(args)

    assert env_file.read_text() == f"AWS_DEFAULT_REGION=us-east-2\nBANXICO_TOKEN={SECRETO}\n"
    assert (folder / "gcp-credenciales.json").read_text() == "{}"
    for path in (env_file, folder / "gcp-credenciales.json"):
        assert stat.S_IMODE(path.stat().st_mode) == 0o640
    assert not list(tmp_path.rglob("*.tmp"))
    output = capsys.readouterr().out
    assert "BANXICO_TOKEN" in output
    assert SECRETO not in output
