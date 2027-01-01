-- Avisa (no falla) si demasiados contratos se quedan sin importe en pesos
-- constantes. Lo normal es menos del 0.1%: monedas que el FIX no cubre. Si son
-- muchos más, falta cargar historia de Banxico (`make historia`).
{{ config(severity = 'warn') }}

select
    count(*) as contratos,
    count(*) filter (importe_mxn_real is null) as sin_convertir
from {{ ref('fct_contratos') }}
having count(*) filter (importe_mxn_real is null) > 0.005 * count(*)
