-- El importe en pesos debe ser igual al original cuando la moneda es MXN, y
-- el importe real no puede existir sin importe en pesos ni sin INPC.

select contrato_id, moneda, importe, importe_mxn, importe_mxn_real
from {{ ref('fct_contratos') }}
where (moneda = 'MXN' and importe_mxn is distinct from importe)
    or (moneda = 'USD' and tipo_cambio_fix is not null
        and abs(importe_mxn - importe * tipo_cambio_fix) > 0.01)
    or (importe_mxn_real is not null and (importe_mxn is null or inpc is null))
    or (inpc is not null and inpc <= 0)
