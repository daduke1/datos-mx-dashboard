"""Línea de comandos del proyecto. Corre ``datos-mx --help`` para ver las opciones."""

from __future__ import annotations

import argparse
import logging
from datetime import date
from pathlib import Path

from datos_mx import comprasmx, denue, pipeline
from datos_mx.config import get_settings

SAMPLE = Path("tests") / "fixtures" / "banxico_muestra.json"
INEGI_SAMPLE = Path("tests") / "fixtures" / "inegi_muestra.json"
COMPRASMX_SAMPLE = Path("tests") / "fixtures" / "comprasmx"
DENUE_SAMPLE = Path("tests") / "fixtures" / "denue"


def _add_range(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--desde", type=date.fromisoformat, help="Fecha inicial, aaaa-mm-dd")
    parser.add_argument("--hasta", type=date.fromisoformat, help="Fecha final (por omisión, hoy)")
    parser.add_argument(
        "--dias",
        type=int,
        default=pipeline.DEFAULT_LOOKBACK_DAYS,
        help="Si no se da --desde, cuántos días hacia atrás pedir",
    )


def _resolve_range(args: argparse.Namespace) -> tuple[date, date]:
    end = args.hasta or date.today()
    start = args.desde or pipeline.default_window(end, args.dias)[0]
    return start, end


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="datos-mx", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    _add_range(commands.add_parser("ingestar", help="Descarga de Banxico y del INEGI a bronze"))
    contracts = commands.add_parser(
        "comprasmx", help="Descarga los contratos de ComprasMX a bronze (unos 640 MB)"
    )
    contracts.add_argument(
        "--anios", type=int, nargs="+", help="Años a bajar (por omisión, de 2020 a hoy)"
    )
    establishments = commands.add_parser(
        "denue", help="Descarga los establecimientos del DENUE a bronze (unos 610 MB por edición)"
    )
    establishments.add_argument(
        "--edicion", help="Edición a bajar, como 2026-11 (por omisión, la más reciente)"
    )
    commands.add_parser("transformar", help="Corre dbt: silver, gold y tests")
    commands.add_parser("exportar", help="Genera el JSON que lee el dashboard")
    _add_range(commands.add_parser("todo", help="Ingestar, transformar y exportar"))
    commands.add_parser("demo", help="Corre todo con datos de ejemplo, sin token")

    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    if args.command in ("ingestar", "todo"):
        start, end = _resolve_range(args)
        pipeline.ingest_banxico(start, end)
        # El INEGI no acepta rango: siempre se baja la serie completa.
        pipeline.ingest_inegi()
    if args.command == "comprasmx":
        comprasmx.ingest_contracts(args.anios)
        comprasmx.convert_to_parquet()
    if args.command == "denue":
        denue.ingest_establishments(args.edicion)
        denue.convert_to_parquet()
    if args.command == "demo":
        pipeline.load_sample(get_settings().home / SAMPLE)
        pipeline.load_inegi_sample(get_settings().home / INEGI_SAMPLE)
        comprasmx.load_sample(get_settings().home / COMPRASMX_SAMPLE)
        denue.load_sample(get_settings().home / DENUE_SAMPLE)
    if args.command in ("transformar", "todo", "demo"):
        pipeline.run_dbt()
    if args.command in ("exportar", "todo", "demo"):
        pipeline.export_dashboard_data()
        comprasmx.export_dashboard_data()
        denue.export_dashboard_data()


if __name__ == "__main__":
    main()
