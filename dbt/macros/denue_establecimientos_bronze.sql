{#
  Los establecimientos del DENUE que dejó la ingesta, en Parquet (todo como
  texto). Lee solo la edición más reciente que terminó de convertirse: la
  carpeta lleva un marcador `_edicion.json` que se escribe al final.

  Si todavía no se ha bajado el DENUE devuelve una tabla vacía con las mismas
  columnas, para que el resto del proyecto se siga construyendo.
#}
{% macro denue_establecimientos_bronze() %}
    {%- set carpeta = env_var("DATOS_MX_BRONZE_DIR", "../data/bronze") ~ "/denue/establecimientos_utf8" -%}
    {%- set edicion = none -%}
    {%- if execute -%}
        {%- set consulta -%}
            select max(regexp_extract(file, 'edicion=([0-9-]+)', 1))
            from glob('{{ carpeta }}/edicion=*/_edicion.json')
        {%- endset -%}
        {%- set edicion = run_query(consulta).columns[0].values()[0] -%}
    {%- endif -%}
    {%- if edicion -%}
        read_parquet(
            '{{ carpeta }}/edicion={{ edicion }}/*.parquet',
            union_by_name = true, hive_partitioning = false
        )
    {%- else -%}
        {%- set columnas = [
            "id", "nom_estab", "raz_social", "codigo_act", "nombre_act", "per_ocu", "cod_postal",
            "cve_ent", "entidad", "cve_mun", "municipio", "localidad", "tipounieco", "latitud",
            "longitud", "fecha_alta", "archivo", "sha256", "edicion"
        ] -%}
        (
            select
                {% for columna in columnas -%}
                cast(null as varchar) as {{ columna }},
                {% endfor -%}
                cast(null as timestamp) as ingerido_en
            where false
        )
    {%- endif -%}
{% endmacro %}
