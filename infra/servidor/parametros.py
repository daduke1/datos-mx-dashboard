"""Convierte los parámetros de AWS Parameter Store en la configuración de la máquina.

Lee por la entrada estándar la salida de::

    aws ssm get-parameters-by-path --path /datos-mx --recursive --with-decryption

y escribe dos cosas:

- ``/datos-mx/env/NOMBRE``      -> una línea ``NOMBRE=valor`` en el archivo de entorno.
- ``/datos-mx/archivos/NOMBRE`` -> el archivo ``NOMBRE`` en la carpeta de secretos.

Así un token nuevo (el de INEGI, por ejemplo) solo necesita un parámetro más:
no hay que tocar Terraform ni este código. Solo usa la biblioteca estándar
porque corre en la máquina, fuera de Docker.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

ENV_NAME = re.compile(r"[A-Z][A-Z0-9_]*")
FILE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


def split_parameters(parameters: list[dict], prefix: str) -> tuple[dict[str, str], dict[str, str]]:
    """Separa los parámetros en variables de entorno y archivos. Ignora el resto."""
    prefix = prefix.rstrip("/")
    env: dict[str, str] = {}
    files: dict[str, str] = {}
    for parameter in parameters:
        name, value = parameter["Name"], parameter["Value"]
        if name.startswith(f"{prefix}/env/"):
            key = name.removeprefix(f"{prefix}/env/")
            if not ENV_NAME.fullmatch(key):
                raise ValueError(f"Nombre de variable no válido: {name}")
            if "\n" in value or "\r" in value:
                # Nunca se imprime el valor: puede ser un token.
                raise ValueError(f"El valor de {name} tiene saltos de línea")
            env[key] = value
        elif name.startswith(f"{prefix}/archivos/"):
            key = name.removeprefix(f"{prefix}/archivos/")
            if not FILE_NAME.fullmatch(key):
                raise ValueError(f"Nombre de archivo no válido: {name}")
            files[key] = value
    return env, files


def write_private(path: Path, text: str) -> None:
    """Escribe el archivo con permisos de solo lectura para su dueño y su grupo."""
    temporary = path.with_name(path.name + ".tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o640)
    with os.fdopen(descriptor, "w", encoding="utf-8") as file:
        file.write(text)
    os.chmod(temporary, 0o640)
    os.replace(temporary, path)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument(
        "--prefijo", required=True, help="Prefijo de los parámetros, como /datos-mx"
    )
    parser.add_argument("--env", required=True, type=Path, help="Archivo de entorno a escribir")
    parser.add_argument("--archivos", required=True, type=Path, help="Carpeta para los archivos")
    args = parser.parse_args(argv)

    env, files = split_parameters(json.load(sys.stdin)["Parameters"], args.prefijo)
    write_private(args.env, "".join(f"{key}={value}\n" for key, value in sorted(env.items())))
    args.archivos.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        write_private(args.archivos / name, content)
    # Solo los nombres, nunca los valores.
    print(f"Variables: {', '.join(sorted(env)) or 'ninguna'}")
    print(f"Archivos: {', '.join(sorted(files)) or 'ninguno'}")


if __name__ == "__main__":
    main()
