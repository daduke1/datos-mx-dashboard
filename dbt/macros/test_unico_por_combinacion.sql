{#
  Test genérico: falla si alguna combinación de columnas aparece más de una
  vez. Es la prueba de que la tabla tiene el grano que decimos.
  (dbt_utils trae uno igual; lo escribimos aquí para no depender del paquete.)
#}
{% test unico_por_combinacion(model, columnas) %}
select
    {{ columnas | join(', ') }},
    count(*) as repeticiones
from {{ model }}
group by {{ columnas | join(', ') }}
having count(*) > 1
{% endtest %}
