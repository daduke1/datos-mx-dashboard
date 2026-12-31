"""Contratos públicos de ComprasMX: descarga, bronze y exportación al dashboard.

ComprasMX no tiene API. Publica un CSV de contratos por año en una URL fija::

    https://upcp-cnetservicios.buengobierno.gob.mx/norah/documentos/recursos/
        lck/expedientes/obtener/Contratos_ComprasMX_2026.csv

Lo que hay que saber de la fuente:

- Cada archivo es una foto completa: no hay "lo nuevo desde ayer". El año del
  archivo es el año de inicio del contrato, y los archivos de años pasados
  siguen recibiendo publicaciones, así que se bajan todos en cada corrida.
- El servidor no manda ``ETag`` ni ``Last-Modified`` y no acepta ``HEAD``. Para
  saber si un archivo cambió hay que bajarlo y comparar su sha256.
- Un archivo que todavía no existe responde HTTP 400, no 404.
- Vienen en Windows-1252 con algunos bytes que esa codificación no define, y
  con saltos de línea dentro de campos entre comillas.

Este módulo guarda el original en bronze y lo convierte a Parquet sin limpiar
nada: tipar, deduplicar y renombrar con criterio es trabajo de dbt.
"""

from __future__ import annotations

import codecs
import csv
import gzip
import hashlib
import json
import logging
import os
import tempfile
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb
import httpx

from datos_mx.config import Settings, get_settings

log = logging.getLogger(__name__)

BASE_URL = "https://upcp-cnetservicios.buengobierno.gob.mx"
FILE_PATH = "/norah/documentos/recursos/lck/expedientes/obtener/{name}.csv"
FIRST_YEAR = 2020
# Hasta 2024 la plataforma se llamaba CompraNet, y el nombre del archivo lo conserva.
FIRST_YEAR_COMPRASMX = 2025

DATASET = Path("comprasmx") / "contratos"
PARQUET_DATASET = Path("comprasmx") / "contratos_utf8"

# Las 73 columnas del archivo, en orden: (encabezado de la fuente, nombre en
# Parquet). "Moneda" y "Convenio modificatorio" vienen dos veces: la primera es
# del registro del contrato y la segunda del contrato ya formalizado.
COLUMNS: tuple[tuple[str, str], ...] = (
    ("Orden de gobierno", "orden_gobierno"),
    ("Clave Ramo", "clave_ramo"),
    ("Descripción Ramo", "ramo"),
    ("Tipo de Institución", "tipo_institucion"),
    ("Clave Institución", "clave_institucion"),
    ("Siglas de la Institución", "siglas_institucion"),
    ("Institución", "institucion"),
    ("Clave de la UC", "clave_uc"),
    ("Nombre de la UC", "nombre_uc"),
    ("Código del expediente", "codigo_expediente"),
    ("Referencia del expediente", "referencia_expediente"),
    ("Título del expediente", "titulo_expediente"),
    ("Partida específica", "partida_especifica"),
    ("Ley", "ley"),
    ("Tipo Procedimiento", "tipo_procedimiento"),
    ("Artículo de excepción", "articulo_excepcion"),
    ("Descripción excepción", "descripcion_excepcion"),
    ("Contrato marco", "contrato_marco"),
    ("Compra consolidada", "compra_consolidada"),
    ("Núm. Proc. Consolidación", "num_proc_consolidacion"),
    ("Nombre Proc. Consolidación", "nombre_proc_consolidacion"),
    ("Tipo Proc. Consolidación", "tipo_proc_consolidacion"),
    ("Art. EXC. Proc. Consolidación", "art_exc_proc_consolidacion"),
    ("Número de procedimiento", "numero_procedimiento"),
    ("Tipo de contratación", "tipo_contratacion"),
    ("Carácter del procedimiento", "caracter_procedimiento"),
    ("Forma de participación", "forma_participacion"),
    ("La contratación es por Caso fortuito o fuerza mayor", "caso_fortuito"),
    ("Crédito externo", "credito_externo"),
    ("Organismo financiero", "organismo_financiero"),
    ("Clave del programa federal", "programa_federal"),
    ("Clave de cartera SHCP", "clave_cartera_shcp"),
    ("Fecha de publicación", "fecha_publicacion"),
    ("Fecha de apertura", "fecha_apertura"),
    ("Fecha de fallo", "fecha_fallo"),
    ("Código del contrato", "codigo_contrato"),
    ("Núm. del contrato", "numero_contrato"),
    ("Título del contrato", "titulo_contrato"),
    ("Descripción del contrato", "descripcion_contrato"),
    ("Contrato plurianual", "contrato_plurianual"),
    ("Estatus DRC", "estatus_drc"),
    ("Fecha de inicio del contrato", "fecha_inicio"),
    ("Fecha de fin del contrato", "fecha_fin"),
    ("Fecha de firma del contrato", "fecha_firma"),
    ("Importe DRC", "importe_drc"),
    ("Moneda", "moneda"),
    ("Convenio modificatorio", "convenio_modificatorio"),
    ("Código Ref. Contrato", "codigo_ref_contrato"),
    ("Estatus Contrato", "estatus_contrato"),
    ("Fecha firma contrato", "fecha_firma_formalizado"),
    ("Tipo de contrato", "tipo_contrato"),
    ("Monto sin imp./mínimo", "monto_minimo_sin_imp"),
    ("Monto mínimo con imp.", "monto_minimo_con_imp"),
    ("Monto sin imp./máximo", "monto_maximo_sin_imp"),
    ("Monto máximo con imp.", "monto_maximo_con_imp"),
    ("Moneda", "moneda_formalizado"),
    ("Convenio modificatorio", "convenio_modificatorio_formalizado"),
    ("Código Ref. último convenio", "codigo_ref_ultimo_convenio"),
    ("Fecha fin último conv", "fecha_fin_ultimo_convenio"),
    ("Monto sin imp./mínimo último conv", "monto_minimo_sin_imp_ultimo_convenio"),
    ("Monto mínimo con imp. último conv", "monto_minimo_con_imp_ultimo_convenio"),
    ("Monto sin imp./máximo último conv", "monto_maximo_sin_imp_ultimo_convenio"),
    ("Monto máximo con imp. último conv", "monto_maximo_con_imp_ultimo_convenio"),
    ("Fecha firma último conv", "fecha_firma_ultimo_convenio"),
    ("rfc", "rfc"),
    ("Proveedor o contratista", "proveedor"),
    ("Folio en el RUPC", "folio_rupc"),
    ("País de la empresa", "pais_empresa"),
    ("Nacionalidad proveedor o contratista", "nacionalidad_proveedor"),
    ("Proveedor/contratista con auto registro en CompraNet", "auto_registro_compranet"),
    ("Estratificación", "estratificacion"),
    ("origen", "origen"),
    ("Dirección del anuncio", "url_anuncio"),
)


class ComprasMXError(RuntimeError):
    """La descarga o el archivo tienen un problema que reintentar no arregla."""


# ---------- Nombres y rutas ----------


def file_name(year: int) -> str:
    """Nombre del archivo de contratos de un año, sin extensión."""
    platform = "ComprasMX" if year >= FIRST_YEAR_COMPRASMX else "CompraNet"
    return f"Contratos_{platform}_{year}"


def default_years(today: date) -> list[int]:
    return list(range(FIRST_YEAR, today.year + 1))


def base_url() -> str:
    return os.environ.get("COMPRASMX_BASE_URL", BASE_URL)


# ---------- Cliente ----------


@dataclass(frozen=True)
class Download:
    """Lo que se sabe de un archivo recién bajado."""

    url: str
    size: int  # bytes del CSV original, antes de comprimir
    sha256: str  # del CSV original


class ComprasMXClient:
    def __init__(
        self,
        *,
        base_url: str = BASE_URL,
        transport: httpx.BaseTransport | None = None,
        max_retries: int = 4,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        # ``transport`` y ``sleep`` se reemplazan en los tests para no tocar la
        # red ni esperar de verdad.
        self._http = httpx.Client(
            base_url=base_url.rstrip("/"),
            headers={"User-Agent": "datos-mx-pipeline/0.1"},
            # Los archivos grandes pesan cerca de 180 MB.
            timeout=httpx.Timeout(30.0, read=300.0),
            transport=transport,
        )
        self._max_retries = max_retries
        self._sleep = sleep

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> ComprasMXClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def download(self, name: str, destination: Path) -> Download | None:
        """Baja un archivo y lo deja comprimido en ``destination``.

        Devuelve ``None`` si la fuente todavía no lo publica (por ejemplo, el
        archivo del año nuevo en los primeros días de enero).
        """
        path = FILE_PATH.format(name=name)
        for attempt in range(self._max_retries + 1):
            is_last = attempt == self._max_retries
            try:
                return self._download_once(path, destination)
            except _RetryableError as error:
                destination.unlink(missing_ok=True)
                if is_last:
                    raise ComprasMXError(f"No se pudo bajar {name}: {error}") from error
                log.warning("Reintento en %.0f s por %s", 2.0**attempt, error)
                self._sleep(2.0**attempt)
        raise AssertionError("inalcanzable")  # pragma: no cover

    def _download_once(self, path: str, destination: Path) -> Download | None:
        digest = hashlib.sha256()
        size = 0
        try:
            with self._http.stream("GET", path) as response:
                if response.status_code == 400 and _is_missing_file(response):
                    return None
                if response.status_code >= 500:
                    raise _RetryableError(f"HTTP {response.status_code}")
                if response.status_code != 200:
                    raise ComprasMXError(f"ComprasMX respondió HTTP {response.status_code}")

                # Se comprime al vuelo: el CSV baja a la décima parte y gzip es
                # sin pérdida, así que bronze sigue teniendo el original exacto.
                with gzip.open(destination, "wb", compresslevel=6) as output:
                    for chunk in response.iter_bytes(1 << 20):
                        digest.update(chunk)
                        size += len(chunk)
                        output.write(chunk)
                expected = response.headers.get("Content-Length")
                url = str(response.url)
        except httpx.TransportError as error:
            raise _RetryableError(f"error de red ({type(error).__name__})") from error

        # El servidor ignora gzip, así que Content-Length es el tamaño real.
        # Si no coincide, la conexión se cortó a medias.
        if expected is not None and int(expected) != size:
            raise _RetryableError(f"descarga truncada: {size} de {expected} bytes")
        return Download(url=url, size=size, sha256=digest.hexdigest())


class _RetryableError(Exception):
    pass


def _is_missing_file(response: httpx.Response) -> bool:
    response.read()
    try:
        return "no localizado" in str(response.json().get("error", "")).lower()
    except ValueError:
        return False


# ---------- Bronze: el archivo original ----------


def _partition(bronze_dir: Path, ingestion_date: date) -> Path:
    return bronze_dir / DATASET / f"fecha_ingesta={ingestion_date.isoformat()}"


def _versions(bronze_dir: Path, name: str) -> list[dict[str, Any]]:
    """Todas las versiones guardadas de un archivo, de la más vieja a la más nueva."""
    versions = []
    for metadata_path in (bronze_dir / DATASET).glob(f"fecha_ingesta=*/{name}.json"):
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        metadata["ruta"] = metadata_path.with_suffix(".csv.gz")
        versions.append(metadata)
    return sorted(versions, key=lambda version: (version["fecha_ingesta"], version["ingerido_en"]))


def ingest_contracts(
    years: Iterable[int] | None = None,
    *,
    ingestion_date: date | None = None,
    client: ComprasMXClient | None = None,
    settings: Settings | None = None,
) -> list[Path]:
    """Baja los archivos de contratos y guarda en bronze los que cambiaron.

    Devuelve las rutas escritas. Un archivo idéntico al último guardado no se
    vuelve a guardar: así bronze crece solo cuando la fuente cambia.
    """
    settings = settings or get_settings()
    ingestion_date = ingestion_date or datetime.now(UTC).date()
    years = list(years) if years is not None else default_years(ingestion_date)
    partition = _partition(settings.bronze_dir, ingestion_date)
    partition.mkdir(parents=True, exist_ok=True)

    owns_client = client is None
    if client is None:
        client = ComprasMXClient(base_url=base_url())
    written: list[Path] = []
    try:
        for year in years:
            name = file_name(year)
            target = partition / f"{name}.csv.gz"
            # Se baja a un archivo temporal y al final se renombra: si el
            # proceso muere a medias, nunca queda un archivo incompleto.
            temporary = partition / f"{name}.csv.gz.tmp"
            download = client.download(name, temporary)
            if download is None:
                log.info("ComprasMX todavía no publica %s", name)
                continue

            previous = _versions(settings.bronze_dir, name)
            if previous and previous[-1]["sha256"] == download.sha256:
                temporary.unlink()
                log.info("%s no cambió desde %s", name, previous[-1]["fecha_ingesta"])
                continue

            os.replace(temporary, target)
            metadata = {
                "fuente": "comprasmx_datos_abiertos",
                "archivo": name,
                "url": download.url,
                "bytes": download.size,
                "sha256": download.sha256,
                "fecha_ingesta": ingestion_date.isoformat(),
                "ingerido_en": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
            }
            _write_json(target.with_name(f"{name}.json"), metadata)
            written.append(target)
            log.info("Bronze: %s (%.1f MB)", target, download.size / 1e6)
    finally:
        if owns_client:
            client.close()
        if not any(partition.iterdir()):
            partition.rmdir()
    return written


def _write_json(path: Path, document: dict[str, Any]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, path)


# ---------- De Windows-1252 a Parquet ----------


def _latin1_fallback(error: UnicodeError) -> tuple[str, int]:
    """Deja pasar los bytes que Windows-1252 no define (0x81, 0x8D, 0x8F, 0x90, 0x9D).

    Aparecen en unas cuantas filas con texto que la fuente convirtió mal. Se
    leen como latin-1 para no perder la fila ni inventar un carácter.
    """
    if not isinstance(error, UnicodeDecodeError):
        raise error
    return error.object[error.start : error.end].decode("latin-1"), error.end


codecs.register_error("cp1252_o_latin1", _latin1_fallback)


def decode_to_utf8(source: Path, destination: Path) -> None:
    """Copia un ``.csv.gz`` en Windows-1252 a un CSV en UTF-8, sin cargarlo en memoria."""
    decoder = codecs.getincrementaldecoder("cp1252")("cp1252_o_latin1")
    with (
        gzip.open(source, "rb") as raw,
        destination.open("w", encoding="utf-8", newline="") as output,
    ):
        while chunk := raw.read(1 << 22):
            output.write(decoder.decode(chunk))
        output.write(decoder.decode(b"", final=True))


def _check_header(csv_path: Path, name: str) -> None:
    """Falla si la fuente cambió sus columnas, en vez de cargar datos corridos."""
    with csv_path.open(encoding="utf-8", newline="") as file:
        header = next(csv.reader(file), [])
    expected = [source for source, _ in COLUMNS]
    if [column.strip() for column in header] != expected:
        different = [
            f"{position}: esperaba «{wanted}» y llegó «{got}»"
            for position, (wanted, got) in enumerate(zip(expected, header, strict=False))
            if wanted != got.strip()
        ]
        raise ComprasMXError(
            f"{name} cambió de columnas ({len(header)} en vez de {len(expected)}). "
            + "; ".join(different[:5])
        )


def convert_to_parquet(*, settings: Settings | None = None) -> list[Path]:
    """Deja en Parquet la versión más reciente de cada archivo de bronze.

    El Parquet tiene las mismas filas y los mismos textos que el CSV: solo
    cambian la codificación (UTF-8) y los nombres de columna. Es lo que lee dbt,
    porque DuckDB no entiende la codificación original. Si se borra, se
    reconstruye desde los ``.csv.gz``.
    """
    settings = settings or get_settings()
    folder = settings.bronze_dir / PARQUET_DATASET
    folder.mkdir(parents=True, exist_ok=True)
    names = sorted(
        {path.stem for path in (settings.bronze_dir / DATASET).glob("fecha_ingesta=*/*.json")}
    )
    written: list[Path] = []
    con = duckdb.connect()
    try:
        for name in names:
            version = _versions(settings.bronze_dir, name)[-1]
            target = folder / f"{name}.parquet"
            if target.exists() and _parquet_sha256(con, target) == version["sha256"]:
                continue
            _convert_one(con, version, target)
            written.append(target)
            log.info("Parquet: %s", target)
    finally:
        con.close()
    return written


def _parquet_sha256(con: duckdb.DuckDBPyConnection, path: Path) -> str | None:
    row = con.execute("select any_value(sha256) from read_parquet(?)", [str(path)]).fetchone()
    return row[0] if row else None


def _convert_one(con: duckdb.DuckDBPyConnection, version: dict[str, Any], target: Path) -> None:
    name = version["archivo"]
    with tempfile.TemporaryDirectory(dir=target.parent) as scratch:
        utf8 = Path(scratch) / f"{name}.csv"
        decode_to_utf8(version["ruta"], utf8)
        _check_header(utf8, name)
        temporary = Path(scratch) / f"{name}.parquet"
        # Todo entra como texto: los tipos se asignan en silver. El lector de
        # DuckDB respeta los saltos de línea dentro de campos entre comillas.
        con.execute(
            f"""
            copy (
                select
                    *,
                    ? as archivo,
                    ? as sha256,
                    cast(? as date) as fecha_ingesta,
                    cast(? as timestamp) as ingerido_en
                from read_csv(
                    ?,
                    header = true,
                    all_varchar = true,
                    names = {[column for _, column in COLUMNS]},
                    delim = ',', quote = '"', escape = '"',
                    strict_mode = true, null_padding = false
                )
            ) to '{temporary}' (format parquet, compression zstd)
            """,
            [
                name,
                version["sha256"],
                version["fecha_ingesta"],
                version["ingerido_en"].rstrip("Z"),
                str(utf8),
            ],
        )
        os.replace(temporary, target)


def load_sample(folder: Path, *, settings: Settings | None = None) -> list[Path]:
    """Carga en bronze la muestra incluida en el repositorio, para probar sin red.

    Los archivos de la muestra tienen el formato exacto de la fuente
    (Windows-1252, 73 columnas, saltos de línea dentro de campos), así que
    recorren el mismo camino que una descarga real.
    """
    settings = settings or get_settings()
    files = {path.stem: path for path in sorted(folder.glob("Contratos_*.csv"))}
    years = [int(name[-4:]) for name in files]

    def handler(request: httpx.Request) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[-1].removesuffix(".csv")
        if name not in files:
            return httpx.Response(400, json={"success": False, "error": "Archivo no localizado."})
        return httpx.Response(200, content=files[name].read_bytes())

    transport = httpx.MockTransport(handler)
    with ComprasMXClient(base_url="https://muestra.local", transport=transport) as client:
        ingest_contracts(
            years, ingestion_date=date(max(years), 12, 31), client=client, settings=settings
        )
    return convert_to_parquet(settings=settings)


# ---------- Exportación al dashboard ----------

TOP = 15


def export_dashboard_data(*, settings: Settings | None = None) -> Path | None:
    """Escribe ``contratos.json`` con los agregados que dibuja el dashboard.

    Solo salen totales y rankings de empresas. No se exporta ningún RFC, y las
    personas físicas aparecen únicamente sumadas. Devuelve ``None`` si todavía
    no hay contratos cargados.
    """
    settings = settings or get_settings()
    con = duckdb.connect(str(settings.warehouse_path), read_only=True)
    try:
        (total,) = con.execute("select count(*) from gold.fct_contratos").fetchone()
        if not total:
            log.info("Dashboard: todavía no hay contratos, no se exporta contratos.json")
            return None

        # Los años con muy pocos contratos (2020 a 2022 traen menos del 1%)
        # cuentan en el total pero no tienen su propio filtro.
        years = [
            row[0]
            for row in con.execute(
                "select anio from gold.fct_contratos group by anio "
                "having count(*) >= 0.01 * ? order by anio",
                [total],
            ).fetchall()
        ]
        summary = _rows(
            con,
            """
            select
                anio,
                count(*) as contratos,
                sum(importe_mxn_real) as importe_mxn_real,
                count(*) filter (grupo_procedimiento = 'Adjudicación directa')
                    as contratos_adjudicacion_directa,
                sum(importe_mxn_real) filter (grupo_procedimiento = 'Adjudicación directa')
                    as importe_adjudicacion_directa,
                count(distinct proveedor_id) as proveedores,
                count(distinct dependencias.clave_institucion) as instituciones,
                count(*) filter (proveedores.tipo_persona = 'fisica')
                    as contratos_personas_fisicas,
                sum(importe_mxn_real) filter (proveedores.tipo_persona = 'fisica')
                    as importe_personas_fisicas,
                count(*) filter (importe_mxn_real is null) as contratos_sin_convertir
            from gold.fct_contratos
            inner join gold.dim_proveedores as proveedores using (proveedor_id)
            inner join gold.dim_dependencias as dependencias using (dependencia_id)
            -- La fila con anio nulo es el total de todos los años.
            group by grouping sets ((anio), ())
            order by anio nulls first
            """,
        )
        monthly = _rows(
            con,
            """
            select
                strftime(mes, '%Y-%m-%d') as mes, grupo_procedimiento,
                contratos, importe_mxn_real
            from gold.rpt_contratos_mensual
            where year(mes) in (select unnest(?))
            order by mes, grupo_procedimiento
            """,
            [years],
        )
        institutions = _top_by_year(
            con,
            """
            select
                anio, siglas, institucion as nombre, orden_gobierno,
                sum(contratos) as contratos,
                sum(importe_mxn_real) as importe_mxn_real,
                sum(importe_mxn_real_adjudicacion_directa) as importe_adjudicacion_directa
            from gold.rpt_contratos_por_institucion
            group by grouping sets (
                (anio, clave_institucion, siglas, institucion, orden_gobierno),
                (clave_institucion, siglas, institucion, orden_gobierno)
            )
            """,
        )
        suppliers = _top_by_year(
            con,
            """
            select
                anio, nombre,
                sum(contratos) as contratos,
                sum(importe_mxn_real) as importe_mxn_real
            from gold.rpt_contratos_por_proveedor
            group by grouping sets ((anio, proveedor_id, nombre), (proveedor_id, nombre))
            """,
        )
        updated_at, base_month = con.execute(
            "select strftime(max(ingerido_en), '%Y-%m-%dT%H:%M:%SZ'), "
            "strftime(max(mes_base_inpc), '%Y-%m-%d') from gold.fct_contratos"
        ).fetchone()
    finally:
        con.close()

    payload = {
        "fuente": "ComprasMX, datos abiertos de contrataciones públicas",
        "fuente_url": "https://comprasmx.buengobierno.gob.mx/datos-abiertos",
        "actualizado_en": updated_at,
        "mes_base_inpc": base_month,
        "anios": years,
        "resumen": summary,
        "mensual": monthly,
        "instituciones": institutions,
        "proveedores": suppliers,
    }
    settings.dashboard_data_dir.mkdir(parents=True, exist_ok=True)
    path = settings.dashboard_data_dir / "contratos.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), "utf-8")
    log.info("Dashboard: %d contratos resumidos en %s", total, path)
    return path


def _top_by_year(con: duckdb.DuckDBPyConnection, sql: str) -> dict[str, list[dict[str, Any]]]:
    """Los primeros ``TOP`` por importe de cada año y del total (llave "todos")."""
    rows = _rows(
        con,
        f"""
        select * from ({sql})
        where importe_mxn_real is not null
        qualify row_number() over (partition by anio order by importe_mxn_real desc) <= {TOP}
        order by anio, importe_mxn_real desc
        """,
    )
    groups: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        year = row.pop("anio")
        groups.setdefault("todos" if year is None else str(year), []).append(row)
    return groups


def _rows(
    con: duckdb.DuckDBPyConnection, sql: str, parameters: list[Any] | None = None
) -> list[dict[str, Any]]:
    cursor = con.execute(sql, parameters or [])
    columns = [column[0] for column in cursor.description]
    return [dict(zip(columns, row, strict=True)) for row in cursor.fetchall()]
