-- Intermedio: una fila por proveedor (por RFC), con su nombre más reciente y
-- ese nombre normalizado para poder cruzarlo con otras fuentes.
--
-- Aquí sigue el RFC completo de todos, igual que en el resto de silver. Gold
-- (`dim_proveedores`) decide qué se expone.

with proveedores as (

    select
        rfc,
        md5(rfc) as proveedor_id,
        any_value(tipo_persona) as tipo_persona,
        max_by(proveedor, coalesce(fecha_publicacion, fecha_inicio)) as nombre,
        max_by(pais_empresa, coalesce(fecha_publicacion, fecha_inicio)) as pais,
        max_by(nacionalidad_proveedor, coalesce(fecha_publicacion, fecha_inicio)) as nacionalidad,
        -- Tamaño de empresa que declara el proveedor (micro, pequeña, mediana...).
        max_by(estratificacion, coalesce(fecha_publicacion, fecha_inicio)) as estratificacion,
        count(*) as contratos,
        min(fecha_inicio) as primer_contrato,
        max(fecha_inicio) as ultimo_contrato
    from {{ ref('stg_comprasmx__contratos') }}
    group by rfc

),

normalizados as (

    select
        *,
        {{ normalizar_razon_social('nombre') }} as nombre_normalizado
    from proveedores

)

select
    *,
    {{ sin_forma_juridica('nombre_normalizado') }} as nombre_sin_forma_juridica
from normalizados
