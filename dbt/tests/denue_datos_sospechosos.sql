-- Avisa (no falla) de establecimientos con coordenadas fuera de México, sin
-- sector reconocido o con una fecha de alta que no se pudo leer.
{{ config(severity = 'warn') }}

select establecimiento_id, latitud, longitud, codigo_actividad, fecha_alta
from {{ ref('stg_denue__establecimientos') }}
where latitud not between 14 and 33
    or longitud not between -119 and -86
    or latitud is null
    or longitud is null
    or sector is null
    or fecha_alta is null
