-- Gold: una fila por serie y periodo. Es la tabla que consultan el dashboard
-- y, más adelante, el agente.

select
    observaciones.serie_id,
    observaciones.fecha,
    observaciones.valor,
    observaciones.ingerido_en
from {{ ref('stg_banxico__observaciones') }} as observaciones
-- Solo las series del catálogo: si el API devuelve algo que no pedimos, no entra.
inner join {{ ref('dim_series') }} as series using (serie_id)
-- Las fechas sin dato ("N/E") se quedan en silver.
where observaciones.valor is not null
