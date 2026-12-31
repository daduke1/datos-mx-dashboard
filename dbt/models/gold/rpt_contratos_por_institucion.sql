-- Gold: cuánto contrató cada institución por año y qué parte fue por
-- adjudicación directa.

select
    contratos.anio,
    dependencias.clave_institucion,
    any_value(dependencias.siglas) as siglas,
    any_value(dependencias.institucion) as institucion,
    any_value(dependencias.orden_gobierno) as orden_gobierno,
    count(*) as contratos,
    count(*) filter (contratos.grupo_procedimiento = 'Adjudicación directa')
        as contratos_adjudicacion_directa,
    sum(contratos.importe_mxn_real) as importe_mxn_real,
    sum(contratos.importe_mxn_real)
        filter (contratos.grupo_procedimiento = 'Adjudicación directa')
        as importe_mxn_real_adjudicacion_directa
from {{ ref('fct_contratos') }} as contratos
inner join {{ ref('dim_dependencias') }} as dependencias using (dependencia_id)
group by contratos.anio, dependencias.clave_institucion
