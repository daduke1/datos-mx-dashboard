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
  complejidad que aquí no paga. Con los contratos de ComprasMX se volvió a
  medir: ver la decisión 19.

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

## 12. INEGI: se baja la serie completa en cada corrida

El API de indicadores del INEGI no acepta rango de fechas: o entrega el último
dato o la serie completa. La corrida diaria pide la serie completa de cada
indicador.

- **Por qué:** el INEGI revisa cifras ya publicadas (el PIB de un trimestre
  cambia varias veces antes de ser definitivo). Bajando todo, las revisiones
  llegan solas y bronze conserva lo que el INEGI decía cada día. Es el mismo
  principio que la ventana de 45 días de Banxico, llevado al extremo.
- **A cambio:** unos 250 KB repetidos por día. La deduplicación de silver es la
  misma: gana la versión de la ingesta más reciente para cada serie y periodo.
- **Idempotencia:** el archivo de bronze se llama igual para la misma fecha de
  corrida, así que reintentar lo reemplaza.

## 13. El token del INEGI va en la dirección, y por eso se trata distinto

En Banxico el token viaja en un encabezado. En el INEGI es parte de la
dirección (`.../BIE-BISE/2.0/<token>?type=json`), y las direcciones terminan en
lugares donde un encabezado no: logs, mensajes de error y metadatos.

| Dónde podía filtrarse | Qué se hizo |
|---|---|
| Metadatos de bronze (`url`) | El cliente entrega la dirección con `<token>` en lugar del valor |
| Mensajes de error | Se reemplaza el token en cualquier texto antes de lanzar el error |
| Traceback de errores de red | El error se lanza sin encadenar la excepción original (`from None`) |
| Logs de `httpx` (registra cada dirección en nivel INFO) | El cliente sube ese logger a WARNING |

Cada fila tiene su test en `tests/test_inegi.py`. El token se lee de la
variable de entorno `INEGI_TOKEN`, igual que el de Banxico.

## 14. Una capa intermedia junta las fuentes

Cada fuente tiene su catálogo (`series_banxico.csv`, `series_inegi.csv`) y su
modelo de silver. Dos modelos intermedios, `int_series__catalogo` e
`int_series__observaciones`, los juntan con las mismas columnas, y gold solo lee
de ahí.

- **Por qué:** agregar una fuente es agregar un `union all` en dos archivos. Ni
  `dim_series`, ni `fct_series_economicas`, ni los tests de rango y frescura
  saben cuántas fuentes hay.
- **Tests entre fuentes:** tener el mismo dato por dos caminos permite
  comprobarlo. `inpc_coincide_entre_fuentes` exige que el INPC del INEGI y el
  que republica Banxico sean iguales mes a mes, y
  `pib_variacion_coincide_con_niveles` que el crecimiento que publica el INEGI
  sea el que sale de dividir los niveles del PIB.

## Detalles del INEGI que conviene saber

- El banco de datos es `BIE-BISE`. `BIE` a secas, que aparece en ejemplos
  viejos, ya no responde.
- Los periodos llegan como `aaaa/pp`. En las series trimestrales `pp` es el
  número de trimestre: `2026/03` es julio a septiembre, no marzo. Por eso la
  frecuencia de cada indicador está en el catálogo. Todo se fecha el primer día
  del periodo (el tercer trimestre queda como 1 de julio).
- Las observaciones llegan de la más reciente a la más antigua, y los valores
  como texto con 20 decimales.
- Los errores llegan como una lista de textos (`"ErrorCode:100"`) con HTTP 400.
- Para cada concepto hay varias claves: serie original, desestacionalizada y
  sus variaciones. El proyecto usa series originales: 735879 (PIB) y 735904 (su
  variación anual). La 736183, que circula en ejemplos, es la variación de la
  serie desestacionalizada; el test de consistencia la delató, porque difería
  hasta 2 puntos de la calculada con los niveles.
- El API de datos no trae el nombre del indicador (está en el catálogo
  `CL_INDICATOR`), así que `titulo_fuente` queda vacío para el INEGI.
- No hay límites documentados. El cliente espera al menos un segundo entre
  consultas y pide hasta 10 indicadores por consulta.
- Al 31 de diciembre de 2026, la consulta de datos respondía incluso con un
  token inválido (los catálogos sí lo rechazan). No se depende de eso: los
  términos del servicio piden token y el pipeline lo exige.
- El IGAE se publica unas ocho semanas después del mes que mide, y el PIB casi
  dos meses después del trimestre. La tolerancia del test de frescura es por
  indicador (`dias_tolerancia` en el catálogo).

## 15. ComprasMX: una fuente de fotos completas, no de consultas por fecha

ComprasMX no tiene API. Publica un CSV de contratos por año, y cada archivo es
una foto completa que se regenera a diario. No manda `ETag` ni `Last-Modified`.

- **Qué se hace:** cada corrida baja los siete archivos (640 MB, unos 20
  segundos), calcula su sha256 y guarda en bronze solo los que cambiaron. El
  original se guarda comprimido con gzip, que no pierde nada.
- **Por qué todos los años:** el año del archivo es el año de inicio del
  contrato, y los archivos de 2023 siguieron recibiendo publicaciones en 2026.
- **A cambio:** no hay backfill. No se le puede pedir a la fuente "cómo estaba
  el archivo el martes"; la historia existe solo desde que el pipeline empezó a
  guardarla. La fecha lógica de Airflow solo decide la carpeta donde cae la
  descarga.
- **Idempotencia:** en bronze, un archivo idéntico al último guardado no se
  vuelve a escribir. En silver queda una fila por contrato y proveedor, la de
  la ingesta más reciente, igual que con Banxico.

## 16. La codificación se arregla en Python y nada más

Los archivos vienen en Windows-1252 con unos cuantos bytes que esa codificación
no define, y DuckDB no los puede leer. Un paso de Python los convierte a
Parquet en UTF-8 con todas las columnas como texto.

- **Por qué no es "limpiar en Python":** el Parquet tiene las mismas filas y
  los mismos textos que el CSV. Los tipos, los nombres finales y los duplicados
  se resuelven en dbt, como en el resto del proyecto.
- **Si la fuente cambia sus columnas, la conversión falla** con un mensaje que
  dice cuál cambió. Es preferible a cargar importes corridos una columna.
- **Lo que no se arregla:** 94 filas traen acentos ya rotos desde el origen
  ("ESTÃNDAR"). Como a veces falta un byte, no hay forma segura de repararlos.

## 17. Pesos constantes y tipo de cambio

`fct_contratos` trae tres importes: el original, en pesos corrientes y en pesos
constantes.

- **Dólares a pesos** con el FIX del día de inicio del contrato. Si ese día no
  hubo FIX (fin de semana o festivo) se usa el del día hábil anterior, con un
  `ASOF JOIN`.
- **Pesos constantes** con el INPC: importe por INPC del mes base entre INPC del
  mes del contrato. El mes base es el último publicado, así que los montos se
  leen "en pesos de hoy". Cambia cada mes; como gold se reconstruye completo,
  toda la tabla queda en la misma base.
- **Mejor nulo que engañoso:** si el FIX encontrado tiene más de 10 días o el
  INPC más de 3 meses, no se usa. Eso pasa cuando falta cargar historia de
  Banxico, y un test avisa.
- **Lo que queda fuera:** 216 contratos en euros, libras, yenes y dólares
  canadienses (0.04%) no se convierten, porque el FIX solo es peso-dólar.
  Agregar esas series de Banxico al catálogo lo resolvería.

## 18. Datos personales: el RFC de personas físicas no sale de silver

Uno de cada cuatro contratos es con una persona física (47,605 personas). Su
RFC es información pública, pero no hace falta para analizar el gasto.

- **Silver** conserva el RFC completo, porque es la llave para quitar duplicados.
- **Gold** solo expone el RFC de empresas. Un test de dbt falla si aparece un
  RFC de 13 caracteres en `dim_proveedores`.
- **El dashboard** no publica ningún RFC, y las personas físicas aparecen solo
  sumadas, nunca por nombre. Un test de Python lo revisa sobre el JSON.
- **Límite honesto:** `proveedor_id` es un hash del RFC para unir tablas. No es
  anonimización: quien conozca un RFC puede calcular su hash.

## 19. Silver sigue reconstruyéndose completo

La decisión 7 dejó pendiente revisar esto al llegar ComprasMX. Medido con los
549 mil contratos: `dbt build` completo, con sus 134 tests, tarda unos 12
segundos. Un modelo incremental no se paga todavía. La razón para cambiarlo
sería guardar la historia de cambios de cada contrato, no la velocidad.

## 20. DENUE: una foto por edición, y se pregunta antes de bajar

El DENUE sale dos veces al año en 25 ZIP (612 MB). Bajarlo a diario sería
desperdicio, y la máquina del despliegue solo trabaja un par de horas al día.

- **Qué se hace:** un DAG semanal pide el catálogo de la descarga masiva (una
  sola petición) y compara la edición más reciente con las que ya están en
  bronze. Solo baja cuando hay una nueva. Bronze guarda los ZIP originales en
  una carpeta por edición, y un marcador `_edicion.json` se escribe al final:
  sin él, la edición no cuenta y la siguiente corrida retoma con lo que falte.
- **La edición se lee dentro del ZIP.** La dirección de la edición vigente no
  lleva fecha, así que el mismo enlace cambia de contenido. Cada ZIP trae sus
  metadatos; si no coinciden con el catálogo, el archivo no se guarda.
- **Una dirección que no existe responde HTTP 200** con una página HTML. El
  cliente revisa que lo que llegó sea un ZIP sano, no el código de estado.
- **El DAG no corre dbt.** Deja los archivos y la corrida diaria de ComprasMX
  reconstruye todo. Así no hay un tercer proceso escribiendo en DuckDB, y el
  cruce se recalcula donde cambia a diario: con los contratos.
- **A cambio:** el catálogo es una API interna del INEGI, sin documentar. Si
  cambia, el DAG falla con un mensaje claro y los datos ya cargados siguen
  sirviendo. Tampoco se detecta si el INEGI corrige archivos dentro de una
  misma edición: para volver a bajarla hay que borrar su carpeta.

## 21. El cruce es por razón social, con reglas fijas

ComprasMX identifica al proveedor por RFC y el DENUE no publica el RFC. Lo
único en común es la razón social, escrita distinto en cada fuente.

- **Normalización** (macro `normalizar_razon_social`): mayúsculas, sin acentos
  ni puntuación, siglas juntas ("S A P I" pasa a "SAPI") y formas jurídicas
  con todas sus letras llevadas a su abreviatura.
- **Dos reglas.** *Exacta*: la misma razón social normalizada.
  *Forma jurídica incompleta*: a una de las dos le falta el final ("SA" contra
  "SA DE CV"), porque algunos nombres llegan cortados en ComprasMX y el DENUE
  se captura en campo.
  La segunda solo se usa si el proveedor no tuvo ninguna coincidencia exacta.
- **Lo que se rechaza a propósito:** formas jurídicas distintas ("SA DE CV"
  contra "SC"), que pueden ser dos empresas, y nombres que corresponden a más
  de un RFC. Es preferible perder una coincidencia que atribuirle locales a la
  empresa equivocada.
- **Resultado con datos reales** (diciembre de 2026): 9,588 de 32,929 empresas
  proveedoras (29%), con el 65% del monto contratado con empresas y 80,240
  establecimientos. De ellas, 9,166 por la regla exacta y 422 por la segunda.
- **Por qué no más:** el DENUE solo trae razón social en 1 de cada 6
  establecimientos, muchas empresas de servicios no tienen un local
  registrado, y otras aparecen con otro nombre ("SEGUROS BANORTE SA DE CV
  GRUPO FINANCIERO BANORTE"). Eso es resolución de entidades, y queda para la
  etapa de IA. El dashboard siempre dice qué parte del monto cubre el cruce.
- **Cómo se prueba:** dos tests unitarios de dbt muestran las reglas con
  ejemplos inventados, caso por caso.

## 22. El cruce no toca a las personas físicas

Sigue la decisión 18, y cuida que el DENUE no la rodee.

- **Solo participan personas morales.** Los proveedores con RFC de 13
  caracteres quedan fuera desde la primera línea del modelo. Sin esto, una
  persona física con contratos quedaría ligada al domicilio y a la actividad
  de su negocio.
- **Solo se compara la razón social**, que el INEGI publica únicamente para
  personas morales. El nombre comercial del establecimiento, que a veces es el
  nombre de su dueño, nunca se usa para cruzar.
- **Sin datos de contacto.** Teléfono, correo y página web no pasan de bronze.
- **Dos candados:** el test de dbt `denue_solo_cruza_con_empresas` falla si una
  persona física o un extranjero aparece con datos del DENUE, y un test de
  Python mete a propósito una persona física que se llama igual que una
  empresa del DENUE y comprueba que no se cruza.

## 23. Seis millones de filas en silver, un resumen en gold

- **Silver** tiene los 6.1 millones de establecimientos de la edición más
  reciente. Se reconstruye completo en cada corrida: 8 segundos de los 23 que
  tarda todo `dbt build` con datos reales. Un modelo incremental no se paga,
  igual que en la decisión 19.
- **Gold** no repite esos 6 millones. Tiene los 80 mil establecimientos de
  proveedores y un resumen del DENUE por entidad, sector y tamaño (4 mil
  filas). El despliegue copia gold completo a BigQuery cada día; con el DENUE
  entero serían cientos de megabytes diarios para responder las mismas
  preguntas.
- **Costo en el despliegue:** unos 970 MB más en disco y en el respaldo de S3
  por edición (ZIP y Parquet), que son un par de centavos de dólar al mes. La
  carga inicial tarda unos 7 minutos y cabe en la ventana diaria.
- **Una empresa no "es" de un estado.** El perfil de cada proveedor dice
  "Varias entidades" si tiene locales en más de una, su sector es el de la
  mayoría de sus establecimientos y su tamaño el del más grande, porque el
  DENUE mide el personal por establecimiento y no por empresa.

## Detalles del DENUE que conviene saber

- 6,148,247 establecimientos en la edición 11/2026. El ID es único dentro de
  una edición.
- Un archivo por sector de actividad, no por estado. El comercio al por menor
  ocupa cuatro archivos y tiene 42% de los establecimientos.
- Los encabezados cambian entre ediciones: mayúsculas en 11/2026, minúsculas
  antes, y columnas que cambian de nombre (`ageb` pasó a `CVE_AGEB`). Por eso
  el Parquet guarda los nombres en minúsculas y la conversión solo exige las
  columnas que usa dbt.
- `FECHA_ALTA` es el mes en que el negocio entró al directorio, no la edición.
  En 367 filas no viene.
- El tamaño es un rango de personal ocupado (de "0 a 5" a "251 y más"), no un
  número.
- Entre los "proveedores" hay dependencias públicas. La Secretaría de Educación
  Pública coincide con 27,566 establecimientos: sus escuelas.

## Detalles de ComprasMX que conviene saber

- 549,313 filas en siete archivos, pero 2020 a 2022 traen menos de 2 mil. El
  grueso está de 2023 en adelante.
- `Moneda` y `Convenio modificatorio` vienen dos veces en el encabezado: una
  del registro del contrato y otra del contrato ya formalizado.
- Hay saltos de línea dentro de campos entre comillas: contar líneas no da el
  número de registros.
- Fechas en dos formatos: `dd/mm/aaaa` (inicio y fin) y `aaaa-mm-dd hh:mm:ss`
  (publicación, fallo y firma). Hay un contrato del año "0222".
- Un archivo que todavía no existe responde HTTP 400, no 404.
- El 76% de los contratos es por adjudicación directa, pero suman el 37% del
  monto: son muchos contratos chicos.
- No incluye a PEMEX ni a CFE.

## Detalles de Banxico que conviene saber

- Las fechas llegan como `dd/mm/aaaa` y los valores como texto.
- `N/E` significa "no existe" (por ejemplo, el tipo de cambio en fin de semana).
  En silver queda como nulo y no pasa a gold.
- Las series mensuales se fechan el día 1 del mes.
- Algunas series traen fechas futuras: la tasa objetivo y la TIIE se publican
  con uno o más días de anticipación.
- Desde julio de 2011 el INPC lo calcula el INEGI; Banxico lo sigue publicando
  en el SIE.
