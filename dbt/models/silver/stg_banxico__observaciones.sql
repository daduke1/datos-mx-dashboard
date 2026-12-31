-- Silver: de la respuesta anidada de Banxico a una tabla plana y tipada.
--
-- La respuesta trae una lista de series y cada serie una lista de datos, así
-- que se "desanida" dos veces. Luego se convierten los textos a fecha y número,
-- y al final se quita lo repetido.

with respuestas as (

    -- Bronze no está dentro de DuckDB: son archivos JSON que se leen directo
    -- del disco. El esquema se declara a mano para no depender de lo que DuckDB
    -- infiera de cada archivo.
    select *
    from read_json(
        '{{ env_var("DATOS_MX_BRONZE_DIR", "../data/bronze") }}/banxico/series_datos/*/*.json',
        columns = {
            metadata: 'STRUCT(ingerido_en TIMESTAMP, desde DATE, hasta DATE, url VARCHAR)',
            respuesta: 'STRUCT(bmx STRUCT(series STRUCT(idSerie VARCHAR, titulo VARCHAR, datos STRUCT(fecha VARCHAR, dato VARCHAR)[])[]))'
        },
        filename = true,
        hive_partitioning = true
    )

),

series as (

    select
        metadata.ingerido_en as ingerido_en,
        fecha_ingesta,
        filename as archivo_origen,
        unnest(respuesta.bmx.series) as serie
    from respuestas

),

observaciones as (

    select
        serie.idSerie as serie_id,
        -- El título llega con espacios de sobra entre palabras.
        regexp_replace(trim(serie.titulo), '\s+', ' ', 'g') as titulo_banxico,
        ingerido_en,
        fecha_ingesta,
        archivo_origen,
        -- Una serie sin datos en el rango llega sin lista y no produce filas.
        unnest(serie.datos) as observacion
    from series

),

tipadas as (

    select
        serie_id,
        strptime(observacion.fecha, '%d/%m/%Y')::date as fecha,
        -- Los valores grandes traen comas de miles ("1,234.56"). "N/E"
        -- significa que no hay dato y queda como nulo.
        try_cast(replace(observacion.dato, ',', '') as double) as valor,
        observacion.dato as valor_original,
        titulo_banxico,
        ingerido_en,
        fecha_ingesta::date as fecha_ingesta,
        archivo_origen
    from observaciones

)

select *
from tipadas
-- La misma fecha llega muchas veces porque cada corrida vuelve a pedir los
-- últimos 45 días. Nos quedamos con la versión más reciente de cada dato; por
-- eso reejecutar un día no duplica filas.
qualify row_number() over (
    partition by serie_id, fecha
    order by ingerido_en desc, archivo_origen desc
) = 1
