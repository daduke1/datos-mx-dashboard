-- Consistencia interna: el crecimiento anual del PIB que publica el INEGI
-- (indicador 735904) debe ser el que sale de dividir los niveles (735879)
-- contra el mismo trimestre del año anterior. Si no coinciden, alguna de las
-- dos claves ya no apunta a la serie original o los periodos se leyeron mal.
with niveles as (

    select
        fecha,
        (valor / lag(valor, 4) over (order by fecha) - 1) * 100 as variacion_calculada
    from {{ ref('fct_series_economicas') }}
    where serie_id = '735879'

)

select
    niveles.fecha,
    niveles.variacion_calculada,
    publicada.valor as variacion_publicada
from niveles
inner join {{ ref('fct_series_economicas') }} as publicada using (fecha)
where publicada.serie_id = '735904'
    and abs(niveles.variacion_calculada - publicada.valor) > 0.05
