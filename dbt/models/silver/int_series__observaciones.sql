-- Las observaciones de todas las fuentes con las mismas columnas. Es lo único
-- que gold necesita saber de cada fuente.

select
    'banxico' as fuente,
    serie_id,
    fecha,
    valor,
    titulo_banxico as titulo_fuente,
    ingerido_en
from {{ ref('stg_banxico__observaciones') }}

union all

select
    'inegi' as fuente,
    serie_id,
    fecha,
    valor,
    -- El API de datos del INEGI no trae el nombre del indicador.
    cast(null as varchar) as titulo_fuente,
    ingerido_en
from {{ ref('stg_inegi__observaciones') }}
