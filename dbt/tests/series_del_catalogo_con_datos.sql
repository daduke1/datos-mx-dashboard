-- Todas las series de los catálogos deben tener datos. Si falta una, la clave
-- está mal escrita o la fuente dejó de publicarla.
select catalogo.serie_id
from {{ ref('int_series__catalogo') }} as catalogo
left join {{ ref('dim_series') }} as series using (serie_id)
where series.serie_id is null
