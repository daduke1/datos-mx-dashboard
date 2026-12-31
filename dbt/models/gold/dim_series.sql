-- Gold: el catálogo que mantenemos a mano (seeds/series_banxico.csv) más lo
-- que los datos dicen de cada serie. El join es interno a propósito: una serie
-- solo aparece cuando ya tiene datos.

with catalogo as (

    select * from {{ ref('series_banxico') }}

),

observado as (

    select
        serie_id,
        max_by(titulo_banxico, ingerido_en) as titulo_fuente,
        min(fecha) as fecha_inicio,
        max(fecha) as fecha_fin,
        count(*) as observaciones
    from {{ ref('stg_banxico__observaciones') }}
    where valor is not null
    group by serie_id

)

select
    catalogo.serie_id,
    catalogo.clave,
    catalogo.nombre,
    'banxico' as fuente,
    catalogo.categoria,
    catalogo.frecuencia,
    catalogo.unidad,
    observado.titulo_fuente,
    observado.fecha_inicio,
    observado.fecha_fin,
    observado.observaciones
from catalogo
inner join observado using (serie_id)
