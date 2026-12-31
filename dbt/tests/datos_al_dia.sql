-- Frescura: avisa (no falla) cuando una serie lleva demasiado tiempo sin dato
-- nuevo. Las diarias toleran 7 días por fines de semana y festivos; las
-- mensuales, 75 días porque se publican al mes siguiente.
{{ config(severity = 'warn') }}

select
    serie_id,
    clave,
    frecuencia,
    fecha_fin,
    current_date - fecha_fin as dias_sin_dato
from {{ ref('dim_series') }}
where current_date - fecha_fin > case frecuencia when 'diaria' then 7 else 75 end
