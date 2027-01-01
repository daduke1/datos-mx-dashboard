# Datos México

Pipeline de datos públicos de México, de la fuente al dashboard. Cubre al Banco
de México (tipo de cambio FIX, tasas de interés e inflación), al INEGI (PIB,
actividad económica y desocupación), a ComprasMX (549 mil contratos públicos
de 2020 a 2026, en pesos constantes) y al DENUE (6.1 millones de
establecimientos, cruzados con los proveedores del gobierno).

```
API de Banxico ──> Bronze ──────────> Silver ───────────> Gold ──────────> Dashboard
API del INEGI  ──┘ JSON original      tipado, sin          tablas para      página
                   por fecha de       duplicados,          consultar        estática
                   ingesta            con tests            
                   └──── Python ────┘ └──────────── dbt + DuckDB ─────────┘
                   └────────────────── orquestado por Airflow ───────────────────┘
```

| Pieza | Herramienta | Dónde está |
|---|---|---|
| Ingesta (Banxico, INEGI, ComprasMX y DENUE) | Python + httpx | `src/datos_mx/` |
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

`make demo` carga en bronze las muestras incluidas en el repositorio (datos
reales de Banxico de octubre de 2024 a diciembre de 2026, las series completas
del INEGI, 302 contratos de ComprasMX y 412 establecimientos del DENUE), corre
dbt con todos sus tests y genera los archivos que lee el dashboard. La página de contratos está en
`http://localhost:8000/contratos.html`.

## Con datos reales

1. Genera tu token de Banxico en <https://www.banxico.org.mx/SieAPIRest/service/v1/token>
   y solicita el del INEGI en <https://www.inegi.org.mx/servicios/api-indicadores/>
   (llega por correo).
2. Copia `.env.example` como `.env` y pega ahí los dos tokens (`BANXICO_TOKEN` e
   `INEGI_TOKEN`). Ese archivo está en `.gitignore`: nunca se sube al repositorio.
3. Corre:

```bash
make historia     # una vez: toda la historia desde 1969
make todo         # después: los últimos 45 días
```

El rango de fechas solo aplica a Banxico. El API del INEGI no acepta rango, así
que cada corrida baja sus series completas.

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

### Establecimientos del DENUE

Tampoco piden token. Conviene haber corrido antes `make contratos`, porque lo
interesante es el cruce con los proveedores:

```bash
make denue        # baja los 25 archivos (610 MB), reconstruye y exporta
```

La descarga tarda unos 5 minutos, la conversión a Parquet uno y dbt medio
minuto. El DENUE sale dos veces al año: si la edición más reciente ya está en
disco, el comando no baja nada. Para otra edición:
`uv run datos-mx denue --edicion 2026-05`.

El cruce es por razón social, porque el DENUE no publica el RFC. Con los datos
de diciembre de 2026 encuentra a 9,588 de las 32,929 empresas proveedoras
(29%), que concentran el 65% del monto contratado con empresas. Las personas
físicas no entran al cruce. El detalle está en las decisiones 20 a 23.

## Con Airflow

```bash
make airflow      # abre http://localhost:8080
```

El usuario es `admin` y la contraseña aparece en los logs la primera vez. El DAG
`banxico_diario` corre de lunes a viernes a las 13:00, hora de la Ciudad de
México. Las tareas `ingestar` (Banxico) e `ingestar_inegi` corren en paralelo y
después siguen `transformar` y `exportar`. El DAG `comprasmx_diario` corre todos
los días a las 5:00 con cuatro tareas: `descargar`, `convertir`, `transformar` y
`exportar`. El DAG `denue_semanal` corre los lunes a las 4:00: pregunta al INEGI
si hay edición nueva y solo entonces la baja y la convierte. No corre dbt; la
edición nueva entra con la siguiente corrida de `comprasmx_diario`.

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
- **Silver** (`silver.stg_banxico__observaciones` y
  `silver.stg_inegi__observaciones`): una fila por serie y fecha, con tipos
  correctos y sin duplicados. Dos modelos intermedios (`int_series__*`) juntan
  las fuentes con las mismas columnas. `silver.stg_comprasmx__contratos` tiene una
  fila por contrato y proveedor. `silver.stg_denue__establecimientos` tiene los
  6.1 millones de establecimientos de la edición más reciente, y
  `silver.int_denue__establecimientos_de_proveedores` el cruce con los
  proveedores.
- **Gold**:
  - `gold.dim_series`: el catálogo de series.
  - `gold.fct_series_economicas`: una fila por serie y periodo.
  - `gold.rpt_indicadores_recientes`: el último dato de cada serie, el anterior
    y el de hace un año.
  - `gold.fct_contratos`: una fila por contrato, con el importe original, en
    pesos (FIX) y en pesos constantes (INPC).
  - `gold.dim_proveedores`: proveedores por RFC. El RFC de personas físicas no
    se expone. Para las empresas halladas en el DENUE trae cuántos
    establecimientos tienen, dónde, de qué sector y de qué tamaño.
  - `gold.dim_establecimientos_proveedores`: los establecimientos del DENUE que
    pertenecen a proveedores, uno por fila. Solo empresas.
  - `gold.rpt_establecimientos_por_entidad_sector`: el DENUE completo resumido
    por entidad, sector y tamaño.
  - `gold.dim_dependencias`: instituciones y unidades compradoras.
  - `gold.rpt_contratos_mensual`, `rpt_contratos_por_institucion` y
    `rpt_contratos_por_proveedor`: los agregados del dashboard.

Los contratos de ComprasMX llegan en Windows-1252. Bronze guarda el CSV
original comprimido (`bronze/comprasmx/contratos/`) y una copia en Parquet y
UTF-8 con todo como texto (`bronze/comprasmx/contratos_utf8/`), que es la que
lee dbt.

El DENUE llega en ZIP con CSV en Latin-1. Bronze guarda los ZIP originales en
una carpeta por edición (`bronze/denue/establecimientos/edicion=2026-11/`) y
su copia en Parquet (`bronze/denue/establecimientos_utf8/`).

Para explorar los datos: `uv run python -c "import duckdb; duckdb.connect('data/warehouse.duckdb').sql('from gold.rpt_indicadores_recientes').show()"`.

## Agregar una serie

Agrega una fila a [`dbt/seeds/series_banxico.csv`](dbt/seeds/series_banxico.csv)
o a [`dbt/seeds/series_inegi.csv`](dbt/seeds/series_inegi.csv). Esos archivos
son la única lista: Python los lee para saber qué pedir y dbt los carga como
catálogo. Los identificadores se buscan en el
[catálogo de series del SIE](https://www.banxico.org.mx/SieAPIRest/service/v1/doc/catalogoSeries)
y en el [Banco de Indicadores del INEGI](https://www.inegi.org.mx/app/indicadores/).
En el INEGI hay varias claves por concepto (serie original, desestacionalizada y
variaciones): revisa cuál necesitas.

## Tests

```bash
make test         # cliente del API, bronze y el pipeline completo
make lint
```

- **Tests de Python** (`tests/`): los clientes se prueban con respuestas
  simuladas, sin tocar la red. Cubren el límite de consultas, los reintentos,
  que los tokens no aparezcan en errores, logs ni disco, y que reejecutar no
  duplique datos.
- **Tests de dbt** (`dbt/`): 183 tests de datos y 2 unitarios que corren en
  cada ejecución. Los unitarios prueban las reglas del cruce con el DENUE con
  ejemplos inventados. Los de datos revisan
  llaves únicas, nulos, valores permitidos, relaciones entre tablas, rangos
  creíbles por serie, qué tan recientes son los datos y que las fuentes
  coincidan entre sí (el INPC del INEGI contra el que republica Banxico).
- **CI**: en cada pull request, GitHub Actions corre el lint, los tests, el
  pipeline completo con la muestra y verifica que el DAG cargue en Airflow.

## Fuente y licencia de los datos

- Fuente: Banco de México, Sistema de Información Económica,
  <https://www.banxico.org.mx/SieInternet/>.
- Fuente: INEGI, Banco de Indicadores, <https://www.inegi.org.mx/app/indicadores/>.
- Fuente: ComprasMX, datos abiertos de contrataciones públicas,
  <https://comprasmx.buengobierno.gob.mx/datos-abiertos>. No incluye a PEMEX ni
  a CFE. La conversión a pesos y a pesos constantes y la agrupación de
  procedimientos son cálculos propios.

- Fuente: INEGI, Directorio Estadístico Nacional de Unidades Económicas
  (DENUE), <https://www.inegi.org.mx/app/descarga/?ti=6>. El cruce con los
  proveedores de ComprasMX y el perfil de cada empresa son cálculos propios.

Los valores se publican como los entrega cada fuente; las comparaciones contra
el dato anterior y contra hace un año son cálculos propios.

## Lo que sigue

1. Clasificación de contratos con Claude y un agente que cite sus fuentes.
   Ahí entra también la resolución de entidades: encontrar en el DENUE a las
   empresas que hoy no coinciden porque su nombre está escrito distinto.
