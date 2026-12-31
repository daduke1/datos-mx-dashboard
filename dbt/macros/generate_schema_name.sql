{#
  Por omisión dbt nombra los esquemas "main_silver" y "main_gold" (esquema del
  perfil + esquema del modelo). Con esta macro quedan como "silver" y "gold".
#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if custom_schema_name is none -%}
        {{ target.schema }}
    {%- else -%}
        {{ custom_schema_name | trim }}
    {%- endif -%}
{%- endmacro %}
