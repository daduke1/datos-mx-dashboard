-- Silver: de la respuesta anidada del INEGI a una tabla plana y tipada.
--
-- La respuesta trae una lista de series ("Series") y cada serie una lista de
-- observaciones, así que se "desanida" dos veces, igual que con Banxico.

with respuestas as (

    -- El esquema se declara a mano para no depender de lo que DuckDB infiera.
    select *
    from read_json(
        '{{ env_var("DATOS_MX_BRONZE_DIR", "../data/bronze") }}/inegi/indicadores/*/*.json',
        columns = {
            metadata: 'STRUCT(ingerido_en TIMESTAMP, url VARCHAR)',
            respuesta: 'STRUCT(Series STRUCT(INDICADOR VARCHAR, LASTUPDATE VARCHAR, OBSERVATIONS STRUCT(TIME_PERIOD VARCHAR, OBS_VALUE VARCHAR, OBS_STATUS VARCHAR)[])[])'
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
        unnest(respuesta.Series) as serie
    from respuestas

),

observaciones as (

    select
        serie.INDICADOR as serie_id,
        -- "23/11/2026 12:00:00 a. m.": solo interesa la fecha.
        strptime(left(serie.LASTUPDATE, 10), '%d/%m/%Y')::date as actualizado_por_inegi,
        ingerido_en,
        fecha_ingesta,
        archivo_origen,
        unnest(serie.OBSERVATIONS) as observacion
    from series

),

tipadas as (

    select
        observaciones.serie_id,
        observacion.TIME_PERIOD as periodo,
        -- El periodo llega como "aaaa/pp". Lo que significa "pp" depende de la
        -- frecuencia: el mes, o el número de trimestre (2026/03 es
        -- julio-septiembre). Todas las fechas quedan en el primer día del periodo.
        make_date(
            split_part(observacion.TIME_PERIOD, '/', 1)::integer,
            case catalogo.frecuencia
                when 'mensual' then split_part(observacion.TIME_PERIOD, '/', 2)::integer
                when 'trimestral' then (split_part(observacion.TIME_PERIOD, '/', 2)::integer - 1) * 3 + 1
                else 1
            end,
            1
        ) as fecha,
        -- Los valores llegan como texto con 20 decimales.
        try_cast(observacion.OBS_VALUE as double) as valor,
        observacion.OBS_VALUE as valor_original,
        -- Código del INEGI sobre el estado de la cifra (catálogo CL_OBS_STATUS). Se
        -- guarda tal cual llega.
        observacion.OBS_STATUS as estatus,
        observaciones.actualizado_por_inegi,
        observaciones.ingerido_en,
        observaciones.fecha_ingesta::date as fecha_ingesta,
        observaciones.archivo_origen
    from observaciones
    -- La frecuencia sale del catálogo. Un indicador que no esté ahí no entra.
    inner join {{ ref('series_inegi') }} as catalogo using (serie_id)

)

select *
from tipadas
-- Cada corrida baja la serie completa, así que cada periodo llega una vez por
-- día. Nos quedamos con la versión más reciente: si el INEGI revisa una cifra
-- (pasa seguido con el PIB), gana la nueva.
qualify row_number() over (
    partition by serie_id, fecha
    order by ingerido_en desc, archivo_origen desc
) = 1
