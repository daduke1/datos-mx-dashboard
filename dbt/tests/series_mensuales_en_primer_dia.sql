-- Las series mensuales y trimestrales se fechan en el primer día del periodo.
-- Si no, hay dos datos para el mismo periodo o la fecha se leyó mal.
select hechos.serie_id, hechos.fecha
from {{ ref('fct_series_economicas') }} as hechos
inner join {{ ref('dim_series') }} as series using (serie_id)
where (series.frecuencia in ('mensual', 'trimestral') and extract(day from hechos.fecha) <> 1)
    or (series.frecuencia = 'trimestral' and extract(month from hechos.fecha) not in (1, 4, 7, 10))
