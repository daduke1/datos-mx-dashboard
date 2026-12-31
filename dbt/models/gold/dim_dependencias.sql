-- Gold: quién compra. Una fila por unidad compradora (el área que firma el
-- contrato) dentro de su institución, con el ramo y el orden de gobierno.
--
-- La llave incluye a la institución porque unas pocas claves de unidad
-- compradora aparecen bajo dos instituciones (por reorganizaciones).

select
    md5(clave_institucion || '|' || clave_uc) as dependencia_id,
    clave_uc,
    max_by(nombre_uc, coalesce(fecha_publicacion, fecha_inicio)) as unidad_compradora,
    clave_institucion,
    max_by(siglas_institucion, coalesce(fecha_publicacion, fecha_inicio)) as siglas,
    max_by(institucion, coalesce(fecha_publicacion, fecha_inicio)) as institucion,
    max_by(tipo_institucion, coalesce(fecha_publicacion, fecha_inicio)) as tipo_institucion,
    max_by(clave_ramo, coalesce(fecha_publicacion, fecha_inicio)) as clave_ramo,
    max_by(ramo, coalesce(fecha_publicacion, fecha_inicio)) as ramo,
    max_by(orden_gobierno, coalesce(fecha_publicacion, fecha_inicio)) as orden_gobierno,
    count(*) as contratos
from {{ ref('stg_comprasmx__contratos') }}
group by clave_institucion, clave_uc
