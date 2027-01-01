-- Frescura: avisa (no falla) si la publicación más reciente tiene más de 7
-- días. La fuente publica contratos todos los días hábiles.
{{ config(severity = 'warn') }}

select max(fecha_publicacion) as ultima_publicacion
from {{ ref('fct_contratos') }}
having current_date - max(fecha_publicacion)::date > 7
