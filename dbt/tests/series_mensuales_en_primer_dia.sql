-- Las series mensuales se fechan en el primer día del mes. Si no, hay dos
-- datos para el mismo mes o la fecha se leyó mal.
select hechos.serie_id, hechos.fecha
from {{ ref('fct_series_economicas') }} as hechos
inner join {{ ref('dim_series') }} as series using (serie_id)
where series.frecuencia = 'mensual'
    and extract(day from hechos.fecha) <> 1
