-- Gold: el DENUE completo, resumido por entidad, sector y tamaño. Responde
-- cuántos negocios hay, dónde y de qué, y cuántos de ellos son de proveedores
-- del gobierno, sin cargar 6 millones de filas en gold.

select
    establecimientos.edicion,
    establecimientos.cve_entidad,
    establecimientos.entidad,
    establecimientos.sector,
    establecimientos.sector_nombre,
    establecimientos.estrato_personal_orden,
    establecimientos.estrato_personal,
    count(*) as establecimientos,
    count(establecimientos.razon_social) as con_razon_social,
    count(cruce.establecimiento_id) as de_proveedores
from {{ ref('stg_denue__establecimientos') }} as establecimientos
left join {{ ref('int_denue__establecimientos_de_proveedores') }} as cruce using (establecimiento_id)
group by all
