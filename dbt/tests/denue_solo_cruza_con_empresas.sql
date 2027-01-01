-- Privacidad: el cruce con el DENUE es solo de empresas. Falla si una persona
-- física (o un proveedor extranjero, que no está en el DENUE) aparece ligada a
-- un establecimiento o con datos del DENUE en su fila.

select proveedores.proveedor_id, proveedores.tipo_persona
from {{ ref('dim_proveedores') }} as proveedores
left join {{ ref('dim_establecimientos_proveedores') }} as establecimientos using (proveedor_id)
where proveedores.tipo_persona <> 'moral'
    and (
        establecimientos.establecimiento_id is not null
        or proveedores.en_denue
        or proveedores.establecimientos_denue > 0
        or proveedores.sector_denue is not null
        or proveedores.entidad_denue is not null
    )
