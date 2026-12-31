-- Todas las series del catálogo deben tener datos. Si falta una, el
-- identificador está mal escrito o Banxico dejó de publicarla.
select catalogo.serie_id
from {{ ref('series_banxico') }} as catalogo
left join {{ ref('dim_series') }} as series using (serie_id)
where series.serie_id is null
