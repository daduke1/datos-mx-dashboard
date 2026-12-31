-- Cada serie tiene en el catálogo un rango de valores creíbles. Un tipo de
-- cambio de 2,000 pesos o una tasa negativa indican un error de lectura.
select
    hechos.serie_id,
    hechos.fecha,
    hechos.valor,
    catalogo.valor_minimo,
    catalogo.valor_maximo
from {{ ref('fct_series_economicas') }} as hechos
inner join {{ ref('int_series__catalogo') }} as catalogo using (serie_id)
where hechos.valor not between catalogo.valor_minimo and catalogo.valor_maximo
