-- Gold: el último dato de cada serie, el anterior y el de hace un año.

with hechos as (

    select
        serie_id,
        fecha,
        valor,
        lag(fecha) over (partition by serie_id order by fecha) as fecha_anterior,
        lag(valor) over (partition by serie_id order by fecha) as valor_anterior
    from {{ ref('fct_series_economicas') }}

),

ultimos as (

    select *
    from hechos
    qualify row_number() over (partition by serie_id order by fecha desc) = 1

)

select
    series.serie_id,
    series.clave,
    series.nombre,
    series.fuente,
    series.unidad,
    series.frecuencia,
    ultimos.fecha,
    ultimos.valor,
    ultimos.fecha_anterior,
    ultimos.valor_anterior,
    hace_un_anio.fecha as fecha_hace_un_anio,
    hace_un_anio.valor as valor_hace_un_anio
from ultimos
inner join {{ ref('dim_series') }} as series using (serie_id)
-- ASOF JOIN: toma el dato más reciente que no pase de la fecha buscada. Sirve
-- porque hace justo un año pudo ser fin de semana o día festivo, sin dato.
asof left join {{ ref('fct_series_economicas') }} as hace_un_anio
    on ultimos.serie_id = hace_un_anio.serie_id
    and hace_un_anio.fecha <= ultimos.fecha - interval 1 year
