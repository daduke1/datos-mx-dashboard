-- Gold: una fila por proveedor (por RFC).
--
-- En la fuente cada RFC trae siempre el mismo nombre, así que el RFC sirve de
-- llave. Unificar proveedores que aparecen con nombres distintos es una etapa
-- posterior (resolución de entidades).
--
-- Datos personales: 1 de cada 4 contratos es con una persona física. Su RFC es
-- información pública, pero no hace falta exponerlo para analizar el gasto, así
-- que en gold solo queda el de empresas. `proveedor_id` es un identificador
-- para unir tablas, no una forma de anonimizar.

select
    md5(rfc) as proveedor_id,
    case when any_value(tipo_persona) <> 'fisica' then rfc end as rfc,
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
