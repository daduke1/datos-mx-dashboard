# Decisiones de diseño

Qué se eligió, por qué y qué se dejó ir a cambio. Está escrito para poder
explicarlo en una entrevista.

## 1. Bronze guarda la respuesta original

Cada respuesta del API se guarda completa en un JSON, con unos metadatos
(cuándo se pidió y qué rango). No se limpia nada en Python.

- **Por qué:** si mañana se descubre un error en la limpieza, se corrige el SQL
  y se reconstruye todo desde bronze sin volver a consultar a Banxico. También
  queda evidencia de lo que la fuente dijo cada día.
- **A cambio:** se guarda el mismo dato muchas veces (cada corrida vuelve a
  bajar 45 días). Con este volumen son unos kilobytes por día.

## 2. Idempotencia: reejecutar no duplica

Hay dos mecanismos, uno por capa:

1. **En bronze**, el nombre del archivo sale de la fecha de la corrida y del
   rango pedido. Repetir la misma corrida escribe en la misma ruta y reemplaza
   el archivo. Además se escribe primero a un archivo temporal y luego se
   renombra, para que un fallo a medias no deje un JSON roto.
2. **En silver**, un mismo dato aparece en muchos archivos. La consulta se queda
   con la versión de la ingesta más reciente para cada serie y fecha
   (`row_number() ... order by ingerido_en desc`).

El test `test_pipeline_completo_es_idempotente...` lo comprueba: carga datos,
vuelve a cargar el mismo rango con un valor corregido y verifica que el número
de filas no cambia y que gana el valor nuevo.

## 3. Ventana de 45 días en vez de "solo lo de hoy"

La corrida diaria pide los últimos 45 días, no solo el día actual.

- **Por qué:** la inflación del mes se publica con semanas de retraso, Banxico
  corrige datos ya publicados, y si el pipeline falla tres días, la siguiente
  corrida se pone al corriente sola.
- **A cambio:** se baja información repetida. Es una sola petición al API (hasta
  20 series por consulta), muy lejos del límite de 200 cada 5 minutos.

## 4. La lógica vive en un paquete de Python, no en el DAG

Las tareas de Airflow solo llaman funciones de `datos_mx.pipeline`. La línea de
comandos llama a las mismas.

- **Por qué:** se puede probar todo con pytest sin levantar Airflow, y el
  pipeline puede correr en cualquier lado (una laptop, GitHub Actions, un cron)
  sin depender de un proveedor.
- **Lo que aporta Airflow:** horario, reintentos, historial, backfills y una
  interfaz para ver qué falló.

## 5. La fecha lógica de Airflow define el rango

La tarea `ingestar` calcula el rango a partir de la fecha lógica de la corrida,
no de "hoy". Así, reintentar una corrida de la semana pasada pide exactamente lo
mismo que pidió entonces. Es lo que hace que los backfills sean seguros.

`max_active_runs=1` porque DuckDB solo admite un proceso escribiendo a la vez.

## 6. DuckDB como warehouse

- **Por qué:** es un archivo, no un servidor. No cuesta, no se administra, y lee
  JSON y Parquet directo del disco. Para miles o millones de filas sobra.
- **A cambio:** un solo escritor a la vez y nada de usuarios concurrentes. Si el
  proyecto necesitara eso, los modelos de dbt se moverían a Postgres, Snowflake
  o BigQuery cambiando el perfil y poco SQL.

## 7. dbt para transformar y probar

- **Por qué:** el SQL queda versionado, con dependencias explícitas (`ref`) y
  tests declarados junto a cada tabla. `dbt build` construye y prueba en orden:
  si falla un test de silver, gold no se construye.
- **Versión:** se usa dbt Core 1.12 con el adaptador `dbt-duckdb`. La
  especificación pedía dbt 2.x, que ya trae DuckDB integrado, pero no se pudo
  instalar ni probar en el entorno donde se construyó esta versión. Los modelos
  son SQL estándar, así que la migración debería ser corta; queda pendiente.
- **Silver se reconstruye completo** en cada corrida en vez de ser incremental.
  Con 30 mil filas tarda menos de un segundo, y un modelo incremental agrega
  complejidad que aquí no paga. Cuando lleguen los contratos de ComprasMX
  (cientos de miles de filas) habrá que revisarlo.

## 8. El catálogo de series es un CSV

`dbt/seeds/series_banxico.csv` es la única lista de series. Python la lee para
saber qué pedir y dbt la carga como tabla. Trae además el rango de valores
creíbles de cada serie, que usa el test `valores_dentro_de_rango`.

## 9. Manejo de errores del API

| Situación | Qué hace el cliente |
|---|---|
| Límite de consultas (HTTP 400 con `secondsToReset`) | Espera lo que pide Banxico y reintenta |
| El bloqueo dura más de 5.5 minutos (límite diario) | Falla con un error claro |
| Error del servidor (5xx) o de red | Reintenta esperando 1, 2, 4 y 8 segundos |
| Token inválido u otro error 4xx | Falla de inmediato: reintentar no lo arregla |

El token solo viaja en el encabezado `Bmx-Token`, se lee de una variable de
entorno y hay tests que verifican que no aparezca en mensajes de error ni en
los archivos de bronze.

## 10. El dashboard es una página estática

El pipeline exporta un JSON desde gold y la página lo dibuja con SVG, sin
librerías ni servidor.

- **Por qué:** no hay nada que mantener encendido ni base de datos expuesta, y
  se puede alojar en cualquier servicio de archivos estáticos. El visitante
  nunca consulta el API de Banxico, como recomienda su documentación.
- **A cambio:** no hay consultas libres; solo lo que el pipeline exporta. Eso
  llegará con el agente.

## 11. Datos de ejemplo en el repositorio

`tests/fixtures/banxico_muestra.json` tiene la forma exacta de la respuesta del
API, con valores reales de Banxico. Sirve para los tests, para el CI y para que
cualquiera pruebe el proyecto sin token (`make demo`).

## Detalles de Banxico que conviene saber

- Las fechas llegan como `dd/mm/aaaa` y los valores como texto.
- `N/E` significa "no existe" (por ejemplo, el tipo de cambio en fin de semana).
  En silver queda como nulo y no pasa a gold.
- Las series mensuales se fechan el día 1 del mes.
- Algunas series traen fechas futuras: la tasa objetivo y la TIIE se publican
  con uno o más días de anticipación.
- Desde julio de 2011 el INPC lo calcula el INEGI; Banxico lo sigue publicando
  en el SIE.
