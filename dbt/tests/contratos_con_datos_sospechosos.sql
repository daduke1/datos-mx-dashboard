-- Avisa (no falla) de errores de captura de la fuente: importes en cero o
-- negativos, fechas imposibles y contratos que terminan antes de empezar. Son
-- unas cuantas filas; se conservan porque así las publica ComprasMX.
{{ config(severity = 'warn') }}

select contrato_id, importe, fecha_inicio, fecha_fin
from {{ ref('fct_contratos') }}
where importe <= 0
    or fecha_inicio is null
    or fecha_fin < fecha_inicio
    or year(fecha_inicio) <> anio
