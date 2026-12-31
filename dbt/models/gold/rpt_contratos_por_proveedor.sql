-- Gold: cuánto se contrató con cada proveedor por año. Solo empresas: las
-- personas físicas no se listan por nombre en el dashboard.

select
    contratos.anio,
    proveedores.proveedor_id,
    proveedores.nombre,
    proveedores.tipo_persona,
    count(*) as contratos,
    count(distinct contratos.dependencia_id) as unidades_compradoras,
    sum(contratos.importe_mxn_real) as importe_mxn_real
from {{ ref('fct_contratos') }} as contratos
inner join {{ ref('dim_proveedores') }} as proveedores using (proveedor_id)
where proveedores.tipo_persona <> 'fisica'
group by all
