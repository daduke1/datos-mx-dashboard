-- Si un valor no se pudo convertir a número, el texto original debe ser "N/E".
-- Cualquier otra cosa es un formato nuevo del API que hay que atender.
select serie_id, fecha, valor_original
from {{ ref('stg_banxico__observaciones') }}
where valor is null
    and trim(valor_original) <> 'N/E'
