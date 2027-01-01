-- Gold: los establecimientos del DENUE que pertenecen a proveedores del
-- gobierno, una fila por establecimiento. Es el puente entre las dos fuentes.
--
-- Solo hay empresas: el cruce no incluye a personas físicas (ver
-- `int_denue__establecimientos_de_proveedores`). Gold no guarda los 6 millones
-- de establecimientos: esos viven en silver, y aquí están resumidos en
-- `rpt_establecimientos_por_entidad_sector`.

select
    establecimientos.establecimiento_id,
    cruce.proveedor_id,
    cruce.tipo_coincidencia,
    establecimientos.nombre_establecimiento,
    establecimientos.razon_social,
    establecimientos.codigo_actividad,
    establecimientos.actividad,
    establecimientos.sector,
    establecimientos.sector_nombre,
    establecimientos.estrato_personal_orden,
    establecimientos.estrato_personal,
    establecimientos.cve_entidad,
    establecimientos.entidad,
    establecimientos.cve_municipio,
    establecimientos.municipio,
    establecimientos.codigo_postal,
    establecimientos.latitud,
    establecimientos.longitud,
    establecimientos.fecha_alta,
    establecimientos.edicion
from {{ ref('int_denue__establecimientos_de_proveedores') }} as cruce
inner join {{ ref('stg_denue__establecimientos') }} as establecimientos using (establecimiento_id)
