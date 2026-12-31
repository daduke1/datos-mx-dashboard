{#
  Los contratos de ComprasMX que dejó la ingesta, en Parquet (todo como texto).

  Si todavía no se ha corrido esa ingesta no hay archivos, y read_parquet
  fallaría. En ese caso devuelve una tabla vacía con las mismas columnas, para
  que el resto del proyecto (Banxico) se siga construyendo.
#}
{% macro comprasmx_contratos_bronze() %}
    {%- set patron = env_var("DATOS_MX_BRONZE_DIR", "../data/bronze") ~ "/comprasmx/contratos_utf8/*.parquet" -%}
    {%- set hay_archivos = false -%}
    {%- if execute -%}
        {%- set conteo = run_query("select count(*) from glob('" ~ patron ~ "')") -%}
        {%- set hay_archivos = conteo.columns[0].values()[0] > 0 -%}
    {%- endif -%}
    {%- if hay_archivos -%}
        read_parquet('{{ patron }}', union_by_name = true)
    {%- else -%}
        {%- set columnas = [
            "orden_gobierno", "clave_ramo", "ramo", "tipo_institucion", "clave_institucion",
            "siglas_institucion", "institucion", "clave_uc", "nombre_uc", "codigo_expediente",
            "titulo_expediente", "partida_especifica", "ley", "tipo_procedimiento",
            "articulo_excepcion", "contrato_marco", "compra_consolidada", "numero_procedimiento",
            "tipo_contratacion", "caracter_procedimiento", "forma_participacion", "caso_fortuito",
            "credito_externo", "fecha_publicacion", "fecha_apertura", "fecha_fallo",
            "codigo_contrato", "numero_contrato", "titulo_contrato", "descripcion_contrato",
            "contrato_plurianual", "estatus_drc", "fecha_inicio", "fecha_fin", "fecha_firma",
            "importe_drc", "moneda", "convenio_modificatorio", "estatus_contrato", "tipo_contrato",
            "rfc", "proveedor", "pais_empresa", "nacionalidad_proveedor", "estratificacion",
            "origen", "url_anuncio", "archivo", "sha256"
        ] -%}
        (
            select
                {% for columna in columnas -%}
                cast(null as varchar) as {{ columna }},
                {% endfor -%}
                cast(null as date) as fecha_ingesta,
                cast(null as timestamp) as ingerido_en
            where false
        )
    {%- endif -%}
{% endmacro %}
