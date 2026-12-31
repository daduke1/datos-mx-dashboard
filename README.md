# Datos México

Pipeline de datos públicos de México, de la fuente al dashboard. Cubre dos
fuentes: el Banco de México (tipo de cambio FIX, tasas de interés e inflación)
y ComprasMX (549 mil contratos públicos de 2020 a 2026, en pesos constantes).

```
API de Banxico ──> Bronze ──────────> Silver ───────────> Gold ──────────> Dashboard
  (SIE REST)       JSON original      tipado, sin          tablas para      página
                   por fecha de       duplicados,          consultar        estática
                   ingesta            con tests            
                   └──── Python ────┘ └──────────── dbt + DuckDB ─────────┘
                   └────────────────── orquestado por Airflow ───────────────────┘
```

| Pieza | Herramienta | Dónde está |
|---|---|---|
| Ingesta (Banxico y ComprasMX) | Python + httpx | `src/datos_mx/` |
| Transformación y tests de datos | dbt + DuckDB | `dbt/` |
| Orquestación | Apache Airflow 3 | `dags/`, `docker-compose.yml` |
| Dashboard | HTML, CSS y JavaScript sin librerías | `dashboard/` |
| Tests y CI | pytest, ruff, GitHub Actions | `tests/`, `.github/workflows/` |

El porqué de cada decisión está en [docs/DECISIONES.md](docs/DECISIONES.md).

## Probarlo en 2 minutos, sin token

Necesitas [uv](https://docs.astral.sh/uv/getting-started/installation/).

```bash
make instalar     # crea el entorno con Python 3.12 e instala todo
make demo         # corre el pipeline con una muestra incluida en el repositorio
make dashboard    # abre http://localhost:8000
```

`make demo` carga en bronze una respuesta de ejemplo (datos reales de Banxico de
octubre de 2024 a diciembre de 2026) y una muestra de 302 contratos de
ComprasMX, corre dbt con sus 119 tests y genera los archivos que lee el
dashboard. La página de contratos está en `http://localhost:8000/contratos.html`.

## Con datos reales

1. Genera tu token en <https://www.banxico.org.mx/SieAPIRest/service/v1/token>.
2. Copia `.env.example` como `.env` y pega ahí el token. Ese archivo está en
   `.gitignore`: nunca se sube al repositorio.
3. Corre:

```bash
make historia     # una vez: toda la historia desde 1969
make todo         # después: los últimos 45 días
```

Para otro rango: `uv run --env-file .env datos-mx todo --desde 2020-01-01 --hasta 2020-12-31`.

Los pasos también corren por separado: `datos-mx ingestar`, `datos-mx transformar`
y `datos-mx exportar`.

### Contratos de ComprasMX

No piden token. Conviene haber corrido antes `make historia`, porque los
contratos se convierten con el FIX y se deflactan con el INPC de Banxico:

```bash
make contratos    # baja los 7 archivos (640 MB), reconstruye y exporta
```

La descarga tarda unos 20 segundos y dbt otros 12. Las corridas siguientes solo
guardan los archivos que cambiaron. Para bajar algunos años:
`uv run datos-mx comprasmx --anios 2025 2026`.

## Con Airflow

```bash
make airflow      # abre http://localhost:8080
```

El usuario es `admin` y la contraseña aparece en los logs la primera vez. El DAG
`banxico_diario` corre de lunes a viernes a las 13:00, hora de la Ciudad de
México, con tres tareas: `ingestar`, `transformar` y `exportar`. El DAG
`comprasmx_diario` corre todos los días a las 5:00 con cuatro: `descargar`,
`convertir`, `transformar` y `exportar`.

Para recargar un periodo pasado se usa un backfill. Cada corrida vuelve a pedir
su ventana de 45 días y reemplaza sus propios archivos, así que repetirlo no
duplica nada:

```bash
docker compose exec airflow airflow backfill create \
  --dag-id banxico_diario --from-date 2026-01-01 --to-date 2026-03-31
```

## Las capas

- **Bronze** (`data/bronze/`): la respuesta del API tal cual, en JSON, en una
  carpeta por fecha de ingesta. Si un día cambia la limpieza, se rehace desde
  aquí sin volver a consultar a Banxico.
- **Silver** (`silver.stg_banxico__observaciones`): una fila por serie y fecha,
  con tipos correctos y sin duplicados. `silver.stg_comprasmx__contratos`: una
  fila por contrato y proveedor.
- **Gold**:
  - `gold.dim_series`: el catálogo de series.
  - `gold.fct_series_economicas`: una fila por serie y periodo.
  - `gold.rpt_indicadores_recientes`: el último dato de cada serie, el anterior
    y el de hace un año.
  - `gold.fct_contratos`: una fila por contrato, con el importe original, en
    pesos (FIX) y en pesos constantes (INPC).
  - `gold.dim_proveedores`: proveedores por RFC. El RFC de personas físicas no
    se expone.
  - `gold.dim_dependencias`: instituciones y unidades compradoras.
  - `gold.rpt_contratos_mensual`, `rpt_contratos_por_institucion` y
    `rpt_contratos_por_proveedor`: los agregados del dashboard.

Los contratos de ComprasMX llegan en Windows-1252. Bronze guarda el CSV
original comprimido (`bronze/comprasmx/contratos/`) y una copia en Parquet y
UTF-8 con todo como texto (`bronze/comprasmx/contratos_utf8/`), que es la que
lee dbt.

Para explorar los datos: `uv run python -c "import duckdb; duckdb.connect('data/warehouse.duckdb').sql('from gold.rpt_indicadores_recientes').show()"`.

## Agregar una serie

Agrega una fila a [`dbt/seeds/series_banxico.csv`](dbt/seeds/series_banxico.csv).
Ese archivo es la única lista: Python lo lee para saber qué pedir y dbt lo carga
como catálogo. Los identificadores se buscan en el
[catálogo de series del SIE](https://www.banxico.org.mx/SieAPIRest/service/v1/doc/catalogoSeries).

## Tests

```bash
make test         # cliente del API, bronze y el pipeline completo
make lint
```

- **Tests de Python** (`tests/`): el cliente se prueba con respuestas simuladas,
  sin tocar la red. Cubren el límite de consultas, los reintentos, que el token
  no aparezca en errores ni en disco, y que reejecutar no duplique datos.
- **Tests de dbt** (`dbt/`): 119 tests que corren en cada ejecución. Revisan
  llaves únicas, nulos, valores permitidos, relaciones entre tablas, rangos
  creíbles por serie y qué tan recientes son los datos.
- **CI**: en cada pull request, GitHub Actions corre el lint, los tests, el
  pipeline completo con la muestra y verifica que el DAG cargue en Airflow.

## Fuente y licencia de los datos

Fuente: Banco de México, Sistema de Información Económica,
<https://www.banxico.org.mx/SieInternet/>. Los valores se publican como los
entrega el banco; las comparaciones contra el dato anterior y contra hace un año
son cálculos propios.

Fuente: ComprasMX, datos abiertos de contrataciones públicas,
<https://comprasmx.buengobierno.gob.mx/datos-abiertos>. La conversión a pesos y
a pesos constantes y la agrupación de procedimientos son cálculos propios. No
incluye a PEMEX ni a CFE.

## Lo que sigue

1. Indicadores de INEGI sobre la misma base.
2. Establecimientos del DENUE y su cruce con los proveedores de ComprasMX.
3. Clasificación de contratos con Claude y un agente que cite sus fuentes.
