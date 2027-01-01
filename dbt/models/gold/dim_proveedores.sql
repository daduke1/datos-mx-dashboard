-- Gold: una fila por proveedor (por RFC), con lo que el DENUE dice de él.
--
-- En la fuente cada RFC trae siempre el mismo nombre, así que el RFC sirve de
-- llave. Unificar proveedores que aparecen con nombres distintos es una etapa
-- posterior (resolución de entidades).
--
-- Datos personales: 1 de cada 4 contratos es con una persona física. Su RFC es
-- información pública, pero no hace falta exponerlo para analizar el gasto, así
-- que en gold solo queda el de empresas. `proveedor_id` es un identificador
-- para unir tablas, no una forma de anonimizar. Las columnas del DENUE solo se
-- llenan para empresas: las personas físicas no entran al cruce.

with proveedores as (

    select * from {{ ref('int_comprasmx__proveedores') }}

),

establecimientos as (

    select * from {{ ref('dim_establecimientos_proveedores') }}

),

perfil as (

    select
        proveedor_id,
        any_value(tipo_coincidencia) as coincidencia_denue,
        count(*) as establecimientos_denue,
        count(distinct cve_entidad) as entidades_denue,
        -- Una empresa con locales en varios estados no "es" de ninguno.
        case
            when count(distinct cve_entidad) = 1 then any_value(entidad)
            else 'Varias entidades'
        end as entidad_denue,
        -- El tamaño es el de su establecimiento más grande: el DENUE mide el
        -- personal por establecimiento, no por empresa.
        max(estrato_personal_orden) as estrato_personal_denue_orden,
        max_by(estrato_personal, estrato_personal_orden) as estrato_personal_denue
    from establecimientos
    group by proveedor_id

),

sector_principal as (

    -- El sector con más establecimientos de la empresa. Si hay empate gana el
    -- de código menor, para que el resultado no cambie entre corridas.
    select proveedor_id, sector, sector_nombre
    from (
        select proveedor_id, sector, any_value(sector_nombre) as sector_nombre, count(*) as locales
        from establecimientos
        group by proveedor_id, sector
    )
    qualify row_number() over (partition by proveedor_id order by locales desc, sector) = 1

)

select
    proveedores.proveedor_id,
    case when proveedores.tipo_persona <> 'fisica' then proveedores.rfc end as rfc,
    proveedores.tipo_persona,
    proveedores.nombre,
    proveedores.pais,
    proveedores.nacionalidad,
    proveedores.estratificacion,
    proveedores.contratos,
    proveedores.primer_contrato,
    proveedores.ultimo_contrato,

    -- Lo que aporta el DENUE
    perfil.proveedor_id is not null as en_denue,
    perfil.coincidencia_denue,
    coalesce(perfil.establecimientos_denue, 0) as establecimientos_denue,
    perfil.entidades_denue,
    perfil.entidad_denue,
    sector_principal.sector as sector_denue,
    sector_principal.sector_nombre as sector_denue_nombre,
    perfil.estrato_personal_denue_orden,
    perfil.estrato_personal_denue
from proveedores
left join perfil using (proveedor_id)
left join sector_principal using (proveedor_id)
