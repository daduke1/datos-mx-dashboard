-- Si un valor del INEGI no se pudo convertir a número, el texto original debe
-- venir vacío. Cualquier otra cosa es un formato nuevo del API que hay que atender.
select serie_id, periodo, valor_original
from {{ ref('stg_inegi__observaciones') }}
where valor is null
    and trim(coalesce(valor_original, '')) <> ''
