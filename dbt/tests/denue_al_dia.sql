-- Frescura: avisa (no falla) si la edición cargada tiene más de 10 meses. El
-- DENUE sale dos veces al año, así que para entonces ya debería haber otra.
{{ config(severity = 'warn') }}

select max(edicion) as edicion
from {{ ref('stg_denue__establecimientos') }}
having date_diff('month', strptime(max(edicion), '%Y-%m'), current_date) > 10
