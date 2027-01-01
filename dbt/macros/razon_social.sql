{#
  Dos macros para comparar razones sociales entre fuentes que las escriben
  distinto ("Farmacéuticos Maypo, S.A. de C.V." y "FARMACEUTICOS MAYPO SA DE CV").

  normalizar_razon_social: mayúsculas, sin acentos ni puntuación (la Ñ queda
  como N, porque las fuentes escriben tanto "COMPAÑIA" como "COMPANIA"), con
  las siglas juntas ("S A P I" pasa a "SAPI") y las formas jurídicas escritas
  con todas sus letras llevadas a su abreviatura.

  sin_forma_juridica: recibe un nombre ya normalizado y le quita la forma
  jurídica del final ("SA DE CV", "S DE RL DE CV", "SC"...). Sirve para
  reconocer a la misma empresa cuando una fuente escribió "SA" y la otra
  "SA DE CV".

  Son reglas fijas y explicables, sin comparación aproximada: dos nombres
  coinciden o no coinciden.
#}
{% macro normalizar_razon_social(columna) %}
    {#- 1. Mayúsculas y sin acentos. 2. Quita el punto de las siglas: "S.A." -> "SA".
        3. Todo lo que no sea letra, número o "&" pasa a espacio. -#}
    {%- set limpio -%}
        trim(regexp_replace(
            regexp_replace(upper(strip_accents({{ columna }})), '\b([A-Z])\.', '\1', 'g'),
            '[^A-Z0-9&]+', ' ', 'g'
        ))
    {%- endset -%}
    {#- 4. Junta letras sueltas seguidas: "S A DE C V" -> "SA DE CV". -#}
    {%- set siglas -%}
        regexp_replace(regexp_replace(regexp_replace({{ limpio }},
            '\b([A-Z]) ([A-Z]) ([A-Z]) ([A-Z])\b', '\1\2\3\4', 'g'),
            '\b([A-Z]) ([A-Z]) ([A-Z])\b', '\1\2\3', 'g'),
            '\b([A-Z]) ([A-Z])\b', '\1\2', 'g')
    {%- endset -%}
    {#- 5. Formas jurídicas con todas sus letras. El orden importa: la más larga primero. -#}
    {%- set formas = [
        ("SOCIEDAD ANONIMA PROMOTORA DE INVERSION", "SAPI"),
        ("SOCIEDAD ANONIMA BURSATIL", "SAB"),
        ("SOCIEDAD ANONIMA", "SA"),
        ("SOCIEDAD DE RESPONSABILIDAD LIMITADA", "S DE RL"),
        ("SOCIEDAD CIVIL", "SC"),
        ("ASOCIACION CIVIL", "AC"),
        ("DE CAPITAL VARIABLE", "DE CV"),
    ] -%}
    {%- set ns = namespace(expresion=siglas) -%}
    {%- for larga, corta in formas -%}
        {%- set ns.expresion = "replace(" ~ ns.expresion ~ ", '" ~ larga ~ "', '" ~ corta ~ "')" -%}
    {%- endfor -%}
    nullif({{ ns.expresion }}, '')
{% endmacro %}

{% macro sin_forma_juridica(nombre_normalizado) %}
    {%- set tipos = "SA|SAB|SAPI|SAPIB|SAS|S DE RL|SC|SCP|SCL|AC|AP|IAP|ABP|AR|SPR|S EN C|S EN NC|SC DE RL|SPR DE RL|SPR DE RI|AP DE RL" -%}
    nullif(trim(regexp_replace(
        {{ nombre_normalizado }},
        ' ({{ tipos }})( DE CV| DE MI| MI)*( SOFOM| ENR| ER)*$',
        ''
    )), '')
{% endmacro %}
