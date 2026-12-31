-- Reconciliación entre fuentes: el INPC lo calcula el INEGI y Banxico lo
-- vuelve a publicar, así que el mismo mes debe traer el mismo valor en las dos.
-- Si difieren, alguna de las dos ingestas leyó mal o trae un dato atrasado.
select
    banxico.fecha,
    banxico.valor as valor_banxico,
    inegi.valor as valor_inegi
from {{ ref('fct_series_economicas') }} as banxico
inner join {{ ref('fct_series_economicas') }} as inegi using (fecha)
where banxico.serie_id = 'SP1'
    and inegi.serie_id = '910392'
    and abs(banxico.valor - inegi.valor) > 0.001
