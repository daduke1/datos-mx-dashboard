-- Frescura: avisa (no falla) cuando una serie lleva demasiado tiempo sin dato
-- nuevo. La tolerancia depende de la serie: 7 días para las diarias, 75 para
-- las mensuales de Banxico y lo que diga el catálogo para las del INEGI (el
-- PIB de un trimestre se publica casi dos meses después de que termina).
{{ config(severity = 'warn') }}

select
    series.serie_id,
    series.clave,
    series.frecuencia,
    series.fecha_fin,
    current_date - series.fecha_fin as dias_sin_dato
from {{ ref('dim_series') }} as series
inner join {{ ref('int_series__catalogo') }} as catalogo using (serie_id)
where current_date - series.fecha_fin > catalogo.dias_tolerancia
