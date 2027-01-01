"""Establecimientos del DENUE (INEGI): descarga, bronze y exportación al dashboard.

El Directorio Estadístico Nacional de Unidades Económicas lista los negocios
del país: más de 6 millones de establecimientos con nombre, actividad, tamaño y
ubicación. Se publica por ediciones (suelen salir en mayo y en noviembre) como
25 archivos ZIP, uno por sector de actividad::

    https://www.inegi.org.mx/contenidos/masiva/denue/denue_00_46111_csv.zip

Lo que hay que saber de la fuente:

- La lista de archivos sale de la API interna de la página de descarga masiva
  del INEGI. No pide token, pero tampoco está documentada: puede cambiar.
- La edición vigente no lleva fecha en la dirección: la misma dirección cambia
  de contenido cuando sale una edición nueva. La edición real de un archivo se
  lee en ``metadatos/metadatos_denue.txt``, dentro del ZIP.
- Una dirección que no existe responde HTTP 200 con una página HTML. Hay que
  revisar que lo que llegó sea un ZIP, no el código de estado.
- Los CSV vienen en Latin-1, y los nombres de columna cambian entre ediciones
  (mayúsculas en 11/2026, minúsculas antes).

Este módulo guarda los ZIP originales en bronze, una carpeta por edición, y los
convierte a Parquet sin limpiar nada: tipar y cruzar es trabajo de dbt.
"""

from __future__ import annotations

import base64
import codecs
import csv
import hashlib
import json
import logging
import os
import re
import shutil
import tempfile
import time
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import duckdb
import httpx

from datos_mx.config import Settings, get_settings

log = logging.getLogger(__name__)

BASE_URL = "https://www.inegi.org.mx"
CATALOG_PATH = "/app/api/descarga/descarga/descargamasiva/lista/obtenerarchivos"
FILES_PATH = "/contenidos"
# Carpeta del DENUE dentro del árbol de la descarga masiva. Va en base64 en la consulta.
CATALOG_FOLDER = "Otros|DENUE|Actividad económica|"

DATASET = Path("denue") / "establecimientos"
PARQUET_DATASET = Path("denue") / "establecimientos_utf8"
EDITION_MARKER = "_edicion.json"

# Columnas que usa dbt. Si a un archivo le falta alguna, la conversión falla en
# vez de cargar datos a medias. Las demás columnas de la fuente también se
# guardan en el Parquet, pero pueden cambiar de una edición a otra.
REQUIRED_COLUMNS: tuple[str, ...] = (
    "id",
    "nom_estab",
    "raz_social",
    "codigo_act",
    "nombre_act",
    "per_ocu",
    "cod_postal",
    "cve_ent",
    "entidad",
    "cve_mun",
    "municipio",
    "localidad",
    "tipounieco",
    "latitud",
    "longitud",
    "fecha_alta",
)


class DenueError(RuntimeError):
    """La descarga o el archivo tienen un problema que reintentar no arregla."""


class _RetryableError(Exception):
    pass


# ---------- Ediciones ----------


def parse_edition(text: str) -> str | None:
    """Convierte la edición de la fuente ("11/2026", "11_2026") a "2026-11".

    Las ediciones viejas que solo traen el año ("2015") quedan como "2015-00".
    Así el orden alfabético es también el cronológico. Una edición que ya viene
    como "2026-11" se deja igual.
    """
    match = re.search(r"\b(\d{4})-(\d{2})\b", text)
    if match:
        return f"{match.group(1)}-{match.group(2)}"
    match = re.search(r"(\d{2})[/_](\d{4})", text)
    if match:
        return f"{match.group(2)}-{match.group(1)}"
    match = re.search(r"\b(\d{4})\b", text)
    return f"{match.group(1)}-00" if match else None


@dataclass(frozen=True)
class CatalogFile:
    """Un archivo del catálogo de descarga masiva."""

    edition: str  # "2026-11"
    name: str  # "denue_00_46111_csv", sin extensión
    path: str  # "/contenidos/masiva/denue/denue_00_46111_csv.zip"
    title: str  # el sector, como lo nombra el INEGI


@dataclass(frozen=True)
class Download:
    """Lo que se sabe de un archivo recién bajado."""

    url: str
    size: int
    sha256: str


# ---------- Cliente ----------


class DenueClient:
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
            # El archivo más grande pesa 65 MB. Si el servidor deja de mandar
            # datos durante dos minutos, se corta y se reintenta.
            timeout=httpx.Timeout(30.0, read=120.0),
            transport=transport,
        )
        self._max_retries = max_retries
        self._sleep = sleep

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> DenueClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def catalog(self) -> list[CatalogFile]:
        """Los archivos CSV de todas las ediciones que ofrece la descarga masiva."""
        body = {
            "tinfo": "6",
            "ag": "0",
            "prog": "0",
            "cc": "0",
            "subtema": "0",
            "anio": "0",
            "formato": "0",
            "datosAbiertos": "3",
            "titulo": base64.b64encode(CATALOG_FOLDER.encode("utf-8")).decode("ascii"),
            "textoBuscar": "",
            "ingles": "0",
            "tipoInfo": "OTROS",
        }
        entries = self._with_retries("el catálogo del DENUE", lambda: self._catalog_once(body))
        files = []
        for entry in entries:
            edition = parse_edition(str(entry.get("anioInfo", "")))
            logical_path = str(entry.get("pathLogico", ""))
            if not edition or not logical_path or "csv" not in str(entry.get("formatos", "")):
                continue
            name = logical_path.rsplit("/", 1)[-1] + "_csv"
            files.append(
                CatalogFile(
                    edition=edition,
                    name=name,
                    path=f"{FILES_PATH}{logical_path}_csv.zip",
                    title=str(entry.get("titulo", "")).rsplit("|", 1)[-1],
                )
            )
        if not files:
            raise DenueError(
                "El catálogo de descarga masiva del INEGI llegó sin archivos del DENUE. "
                "Es una API interna sin documentar: revisa si cambió."
            )
        return files

    def _catalog_once(self, body: dict[str, str]) -> list[dict[str, Any]]:
        try:
            response = self._http.post(CATALOG_PATH, json=body)
        except httpx.TransportError as error:
            raise _RetryableError(f"error de red ({type(error).__name__})") from error
        if response.status_code >= 500:
            raise _RetryableError(f"HTTP {response.status_code}")
        if response.status_code != 200:
            raise DenueError(f"El catálogo del DENUE respondió HTTP {response.status_code}")
        try:
            entries = response.json()
        except ValueError as error:
            raise DenueError("El catálogo del DENUE no llegó como JSON") from error
        if not isinstance(entries, list):
            raise DenueError("El catálogo del DENUE cambió de forma: ya no es una lista")
        return entries

    def download(self, path: str, destination: Path) -> Download:
        """Baja un ZIP a ``destination`` y comprueba que esté completo."""
        return self._with_retries(
            path.rsplit("/", 1)[-1],
            lambda: self._download_once(path, destination),
            cleanup=lambda: destination.unlink(missing_ok=True),
        )

    def _download_once(self, path: str, destination: Path) -> Download:
        digest = hashlib.sha256()
        size = 0
        try:
            with self._http.stream("GET", path) as response:
                if response.status_code >= 500:
                    raise _RetryableError(f"HTTP {response.status_code}")
                if response.status_code != 200:
                    raise DenueError(f"El INEGI respondió HTTP {response.status_code} en {path}")
                with destination.open("wb") as output:
                    for chunk in response.iter_bytes(1 << 20):
                        digest.update(chunk)
                        size += len(chunk)
                        output.write(chunk)
                expected = response.headers.get("Content-Length")
                url = str(response.url)
        except httpx.TransportError as error:
            raise _RetryableError(f"error de red ({type(error).__name__})") from error

        if expected is not None and int(expected) != size:
            raise _RetryableError(f"descarga truncada: {size} de {expected} bytes")
        with destination.open("rb") as file:
            signature = file.read(2)
        if signature != b"PK":
            # Así responde el INEGI cuando la dirección no existe: HTTP 200 y
            # una página HTML.
            destination.unlink(missing_ok=True)
            raise DenueError(f"{path} no es un ZIP: el INEGI ya no publica ese archivo")
        try:
            with zipfile.ZipFile(destination) as archive:
                damaged = archive.testzip()
        except zipfile.BadZipFile as error:
            raise _RetryableError("el ZIP llegó dañado") from error
        if damaged:
            raise _RetryableError(f"el ZIP llegó dañado ({damaged})")
        return Download(url=url, size=size, sha256=digest.hexdigest())

    def _with_retries(self, what: str, action: Callable[[], Any], cleanup=lambda: None) -> Any:
        for attempt in range(self._max_retries + 1):
            try:
                return action()
            except _RetryableError as error:
                cleanup()
                if attempt == self._max_retries:
                    raise DenueError(f"No se pudo bajar {what}: {error}") from error
                log.warning("Reintento en %.0f s por %s", 2.0**attempt, error)
                self._sleep(2.0**attempt)
        raise AssertionError("inalcanzable")  # pragma: no cover


# ---------- Dentro del ZIP ----------


def zip_edition(path: Path) -> str | None:
    """La edición que declara el propio ZIP en sus metadatos, como "2026-11"."""
    with zipfile.ZipFile(path) as archive:
        members = [name for name in archive.namelist() if name.endswith("metadatos_denue.txt")]
        if not members:
            return None
        text = archive.read(members[0]).decode("utf-8-sig", errors="replace")
    match = re.search(r"^Title:.*\(DENUE\)\s*(.+)$", text, flags=re.MULTILINE)
    return parse_edition(match.group(1)) if match else None


def _data_member(archive: zipfile.ZipFile, name: str) -> str:
    """El CSV de datos dentro del ZIP (también trae un diccionario, que no lo es)."""
    members = [
        member
        for member in archive.namelist()
        if member.lower().endswith(".csv") and "diccionario" not in member.lower()
    ]
    if len(members) != 1:
        raise DenueError(f"{name}: esperaba un CSV de datos en el ZIP y hay {len(members)}")
    return members[0]


# ---------- Bronze: los ZIP originales, por edición ----------


def base_url() -> str:
    return os.environ.get("DENUE_BASE_URL", BASE_URL)


def _edition_folder(bronze_dir: Path, edition: str) -> Path:
    return bronze_dir / DATASET / f"edicion={edition}"


def saved_editions(bronze_dir: Path) -> list[str]:
    """Las ediciones que ya están completas en bronze, de la más vieja a la más nueva."""
    markers = (bronze_dir / DATASET).glob(f"edicion=*/{EDITION_MARKER}")
    return sorted(marker.parent.name.removeprefix("edicion=") for marker in markers)


def ingest_establishments(
    edition: str | None = None,
    *,
    client: DenueClient | None = None,
    settings: Settings | None = None,
) -> list[Path]:
    """Baja a bronze una edición del DENUE, si todavía no está. Devuelve lo que escribió.

    Por omisión baja la edición más reciente del catálogo. Una edición ya
    guardada no se vuelve a bajar: la consulta diaria o semanal solo cuesta una
    petición al catálogo. Si el proceso muere a medias, la siguiente corrida
    retoma con los archivos que faltan.
    """
    settings = settings or get_settings()
    owns_client = client is None
    if client is None:
        client = DenueClient(base_url=base_url())
    written: list[Path] = []
    try:
        catalog = client.catalog()
        editions = sorted({file.edition for file in catalog})
        wanted = parse_edition(edition) if edition else editions[-1]
        files = sorted(
            (file for file in catalog if file.edition == wanted), key=lambda file: file.name
        )
        if not files:
            raise DenueError(
                f"La edición {edition} no está en el catálogo. Hay: {', '.join(editions)}"
            )

        folder = _edition_folder(settings.bronze_dir, wanted)
        if (folder / EDITION_MARKER).exists():
            log.info("DENUE: la edición %s ya está en bronze", wanted)
            return []
        folder.mkdir(parents=True, exist_ok=True)
        log.info("DENUE: bajando la edición %s (%d archivos)", wanted, len(files))

        for file in files:
            target = folder / f"{file.name}.zip"
            if target.exists() and target.with_suffix(".json").exists():
                continue  # quedó de una corrida anterior que no terminó
            # Se baja a un archivo temporal y al final se renombra: nunca queda
            # un ZIP incompleto con el nombre definitivo.
            temporary = folder / f"{file.name}.zip.tmp"
            download = client.download(file.path, temporary)
            found = zip_edition(temporary)
            if found != wanted:
                temporary.unlink()
                raise DenueError(
                    f"{file.name}: el catálogo dice edición {wanted} y el ZIP es de la "
                    f"{found}. El INEGI puede estar publicando una edición nueva: "
                    "vuelve a correr más tarde."
                )
            os.replace(temporary, target)
            _write_json(
                target.with_suffix(".json"),
                {
                    "fuente": "inegi_denue_descarga_masiva",
                    "archivo": file.name,
                    "sector": file.title,
                    "edicion": wanted,
                    "url": download.url,
                    "bytes": download.size,
                    "sha256": download.sha256,
                    "ingerido_en": _now(),
                },
            )
            written.append(target)
            log.info("Bronze: %s (%.1f MB)", target, download.size / 1e6)

        # El marcador se escribe al final: sin él, la edición no está completa
        # y nadie la lee.
        _write_json(
            folder / EDITION_MARKER,
            {
                "edicion": wanted,
                "archivos": [file.name for file in files],
                "completada_en": _now(),
            },
        )
    finally:
        if owns_client:
            client.close()
    return written


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _write_json(path: Path, document: dict[str, Any]) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, path)


# ---------- De ZIP en Latin-1 a Parquet ----------


def convert_to_parquet(*, settings: Settings | None = None) -> list[Path]:
    """Deja en Parquet la edición más reciente que esté completa en bronze.

    El Parquet tiene las mismas filas y los mismos textos que los CSV: solo
    cambian la codificación (UTF-8) y los nombres de columna, que quedan en
    minúsculas porque la fuente los cambia entre ediciones. Es lo que lee dbt.
    Si se borra, se reconstruye desde los ZIP.
    """
    settings = settings or get_settings()
    editions = saved_editions(settings.bronze_dir)
    if not editions:
        return []
    edition = editions[-1]
    source = _edition_folder(settings.bronze_dir, edition)
    folder = settings.bronze_dir / PARQUET_DATASET / f"edicion={edition}"
    folder.mkdir(parents=True, exist_ok=True)
    # Los CSV descomprimidos pesan hasta 380 MB. Van a una carpeta de trabajo
    # fuera de bronze para que un respaldo no se los lleve a medias.
    scratch_root = settings.data_dir / "tmp"
    scratch_root.mkdir(parents=True, exist_ok=True)

    marker = json.loads((source / EDITION_MARKER).read_text(encoding="utf-8"))
    written: list[Path] = []
    con = duckdb.connect()
    try:
        for name in marker["archivos"]:
            metadata = json.loads((source / f"{name}.json").read_text(encoding="utf-8"))
            target = folder / f"{name.removesuffix('_csv')}.parquet"
            if target.exists() and _parquet_sha256(con, target) == metadata["sha256"]:
                continue
            with tempfile.TemporaryDirectory(dir=scratch_root) as scratch:
                _convert_one(con, source / f"{name}.zip", metadata, target, Path(scratch))
            written.append(target)
            log.info("Parquet: %s", target)
    finally:
        con.close()
    # dbt solo lee una edición cuando este marcador existe: así nunca toma una
    # carpeta con la mitad de los archivos convertidos.
    if written or not (folder / EDITION_MARKER).exists():
        _write_json(folder / EDITION_MARKER, {"edicion": edition, "convertida_en": _now()})
    return written


def _parquet_sha256(con: duckdb.DuckDBPyConnection, path: Path) -> str | None:
    row = con.execute("select any_value(sha256) from read_parquet(?)", [str(path)]).fetchone()
    return row[0] if row else None


def _convert_one(
    con: duckdb.DuckDBPyConnection,
    source: Path,
    metadata: dict[str, Any],
    target: Path,
    scratch: Path,
) -> None:
    name = metadata["archivo"]
    utf8 = scratch / f"{name}.csv"
    decoder = codecs.getincrementaldecoder("latin-1")()
    with (
        zipfile.ZipFile(source) as archive,
        archive.open(_data_member(archive, name)) as raw,
        utf8.open("w", encoding="utf-8", newline="") as output,
    ):
        # Por partes, sin cargar en memoria un CSV de cientos de megabytes.
        while chunk := raw.read(1 << 22):
            output.write(decoder.decode(chunk))

    with utf8.open(encoding="utf-8", newline="") as file:
        header = [column.strip().lower() for column in next(csv.reader(file), [])]
    missing = [column for column in REQUIRED_COLUMNS if column not in header]
    if missing or len(set(header)) != len(header):
        raise DenueError(
            f"{name} cambió de columnas. Faltan: {', '.join(missing) or 'ninguna'}. "
            f"Llegaron: {', '.join(header)}"
        )

    temporary = scratch / f"{name}.parquet"
    # Todo entra como texto: los tipos se asignan en silver.
    con.execute(
        f"""
        copy (
            select
                *,
                ? as archivo,
                ? as sha256,
                ? as edicion,
                cast(? as timestamp) as ingerido_en
            from read_csv(
                ?,
                header = true,
                all_varchar = true,
                names = {header},
                delim = ',', quote = '"', escape = '"',
                strict_mode = true, null_padding = false
            )
        ) to '{temporary}' (format parquet, compression zstd)
        """,
        [
            name,
            metadata["sha256"],
            metadata["edicion"],
            metadata["ingerido_en"].rstrip("Z"),
            str(utf8),
        ],
    )
    shutil.move(temporary, target)


def load_sample(folder: Path, *, settings: Settings | None = None) -> list[Path]:
    """Carga en bronze la muestra incluida en el repositorio, para probar sin red.

    La muestra son ZIP con la estructura exacta de la fuente (CSV en Latin-1,
    metadatos y diccionario) y un ``catalogo.json`` con la respuesta del
    catálogo, así que recorren el mismo camino que una descarga real.
    """
    settings = settings or get_settings()
    catalog = (folder / "catalogo.json").read_bytes()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == CATALOG_PATH:
            return httpx.Response(200, content=catalog)
        file = folder / request.url.path.rsplit("/", 1)[-1]
        if not file.exists():
            return httpx.Response(200, text="<html>No encontrado</html>")
        return httpx.Response(200, content=file.read_bytes())

    transport = httpx.MockTransport(handler)
    with DenueClient(base_url="https://muestra.local", transport=transport) as client:
        ingest_establishments(client=client, settings=settings)
    return convert_to_parquet(settings=settings)


# ---------- Exportación al dashboard ----------

TOP = 12


def export_dashboard_data(*, settings: Settings | None = None) -> Path | None:
    """Escribe ``proveedores.json``: qué se sabe de los proveedores gracias al DENUE.

    Solo salen totales por sector, entidad y tamaño. El cruce se hace
    únicamente con empresas, así que aquí no hay personas físicas ni RFC.
    Devuelve ``None`` si todavía no hay DENUE o contratos cargados.
    """
    settings = settings or get_settings()
    con = duckdb.connect(str(settings.warehouse_path), read_only=True)
    try:
        edition, establishments = con.execute(
            "select max(edicion), coalesce(sum(establecimientos), 0) "
            "from gold.rpt_establecimientos_por_entidad_sector"
        ).fetchone()
        (contracts,) = con.execute("select count(*) from gold.fct_contratos").fetchone()
        if not establishments or not contracts:
            log.info("Dashboard: sin DENUE o sin contratos, no se exporta proveedores.json")
            return None

        (with_legal_name,) = con.execute(
            "select sum(con_razon_social) from gold.rpt_establecimientos_por_entidad_sector"
        ).fetchone()
        (linked,) = con.execute(
            "select count(*) from gold.dim_establecimientos_proveedores"
        ).fetchone()
        years = [
            row[0]
            for row in con.execute(
                "select anio from gold.fct_contratos group by anio "
                "having count(*) >= 0.01 * ? order by anio",
                [contracts],
            ).fetchall()
        ]
        summary = _rows(
            con,
            """
            select
                anio,
                sum(proveedores) as empresas,
                coalesce(sum(proveedores) filter (en_denue), 0) as empresas_en_denue,
                coalesce(sum(proveedores) filter (coincidencia_denue = 'exacta'), 0)
                    as empresas_coincidencia_exacta,
                sum(contratos) as contratos,
                coalesce(sum(contratos) filter (en_denue), 0) as contratos_en_denue,
                coalesce(sum(importe_mxn_real), 0) as importe_mxn_real,
                coalesce(sum(importe_mxn_real) filter (en_denue), 0) as importe_en_denue
            from (
                select
                    anio, en_denue, coincidencia_denue,
                    count(distinct proveedor_id) as proveedores,
                    count(*) as contratos,
                    sum(importe_mxn_real) as importe_mxn_real
                from gold.fct_contratos
                inner join gold.dim_proveedores using (proveedor_id)
                where tipo_persona = 'moral'
                -- La fila con anio nulo es el total de todos los años.
                group by grouping sets (
                    (anio, en_denue, coincidencia_denue), (en_denue, coincidencia_denue)
                )
            )
            group by anio
            order by anio nulls first
            """,
        )
        sectors = _by_profile(con, "sector_denue", "sector_denue_nombre")
        states = _by_profile(con, "entidad_denue", "entidad_denue")
        sizes = _by_profile(con, "estrato_personal_denue_orden", "estrato_personal_denue", top=None)
    finally:
        con.close()

    payload = {
        "fuente": "INEGI, Directorio Estadístico Nacional de Unidades Económicas (DENUE)",
        "fuente_url": "https://www.inegi.org.mx/app/mapa/denue/",
        "edicion": edition,
        "establecimientos": establishments,
        "establecimientos_con_razon_social": with_legal_name,
        "establecimientos_de_proveedores": linked,
        "anios": years,
        "resumen": summary,
        "sectores": sectors,
        "entidades": states,
        "tamanos": sizes,
    }
    settings.dashboard_data_dir.mkdir(parents=True, exist_ok=True)
    path = settings.dashboard_data_dir / "proveedores.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), "utf-8")
    log.info("Dashboard: cruce con el DENUE (edición %s) en %s", edition, path)
    return path


def _by_profile(
    con: duckdb.DuckDBPyConnection, key: str, label: str, *, top: int | None = TOP
) -> dict[str, list[dict[str, Any]]]:
    """Monto contratado con las empresas halladas en el DENUE, por una característica suya.

    Devuelve los primeros ``top`` por importe de cada año y del total (llave
    "todos"). Con ``top=None`` devuelve todos, ordenados por ``key``.
    """
    order = key if top is None else "importe_mxn_real desc"
    ranked = "" if top is None else f"where posicion <= {top}"
    rows = _rows(
        con,
        f"""
        select * exclude (posicion, {key})
        from (
            select
                *,
                row_number() over (partition by anio order by importe_mxn_real desc) as posicion
            from (
                select
                    anio, {key}, any_value({label}) as nombre,
                    count(distinct proveedor_id) as empresas,
                    count(*) as contratos,
                    sum(importe_mxn_real) as importe_mxn_real
                from gold.fct_contratos
                inner join gold.dim_proveedores using (proveedor_id)
                where en_denue
                group by grouping sets ((anio, {key}), ({key}))
                having sum(importe_mxn_real) is not null
            )
        )
        {ranked}
        order by anio, {order}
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
