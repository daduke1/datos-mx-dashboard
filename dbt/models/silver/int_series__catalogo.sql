-- Los catálogos de todas las fuentes en una sola tabla. Cada fuente mantiene
-- su propio CSV; aquí se juntan para que gold y los tests no dependan de
-- cuántas fuentes hay.

select
    serie_id,
    clave,
    nombre,
    'banxico' as fuente,
    categoria,
    frecuencia,
    unidad,
    valor_minimo,
    valor_maximo,
    -- Las diarias toleran 7 días por fines de semana y festivos; las
    -- mensuales, 75 días porque se publican al mes siguiente.
    case frecuencia when 'diaria' then 7 else 75 end as dias_tolerancia
from {{ ref('series_banxico') }}

union all

select
    serie_id,
    clave,
    nombre,
    'inegi' as fuente,
    categoria,
    frecuencia,
    unidad,
    valor_minimo,
    valor_maximo,
    dias_tolerancia
from {{ ref('series_inegi') }}
