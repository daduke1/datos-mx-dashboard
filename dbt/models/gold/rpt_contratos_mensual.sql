-- Gold: contratos por mes de inicio y tipo de procedimiento. Alimenta la
-- gráfica mensual del dashboard.

select
    date_trunc('month', fecha_inicio)::date as mes,
    grupo_procedimiento,
    count(*) as contratos,
    sum(importe_mxn) as importe_mxn,
    sum(importe_mxn_real) as importe_mxn_real
from {{ ref('fct_contratos') }}
where fecha_inicio is not null
group by all
