-- El resumen de gold debe sumar exactamente los establecimientos de silver y
-- los del cruce. Falla si un join duplica o pierde filas.

with resumen as (

    select
        coalesce(sum(establecimientos), 0) as establecimientos,
        coalesce(sum(de_proveedores), 0) as de_proveedores
    from {{ ref('rpt_establecimientos_por_entidad_sector') }}

)

select *
from resumen
where establecimientos <> (select count(*) from {{ ref('stg_denue__establecimientos') }})
    or de_proveedores <> (select count(*) from {{ ref('dim_establecimientos_proveedores') }})
