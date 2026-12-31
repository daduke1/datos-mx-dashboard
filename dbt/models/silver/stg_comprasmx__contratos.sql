-- Silver: los contratos de ComprasMX tipados y sin duplicados.
--
-- Bronze trae las 73 columnas como texto, tal como las publica la fuente. Aquí
-- se eligen las que se usan, se convierten a fecha, número y booleano, y se
-- quita lo repetido. No se calcula nada todavía: eso es de gold.

with bronze as (

    select * from {{ comprasmx_contratos_bronze() }}

),

tipadas as (

    select
        -- Llave del contrato
        upper(trim(codigo_contrato)) as codigo_contrato,
        upper(trim(rfc)) as rfc,
        trim(numero_contrato) as numero_contrato,
        upper(trim(codigo_expediente)) as codigo_expediente,
        trim(numero_procedimiento) as numero_procedimiento,

        -- Qué se contrató
        regexp_replace(trim(titulo_contrato), '\s+', ' ', 'g') as titulo_contrato,
        regexp_replace(trim(descripcion_contrato), '\s+', ' ', 'g') as descripcion_contrato,
        tipo_contratacion,
        partida_especifica,

        -- Cómo se contrató
        ley,
        tipo_procedimiento,
        articulo_excepcion,
        caracter_procedimiento,
        forma_participacion,
        contrato_marco,
        compra_consolidada = 'SI' as es_compra_consolidada,
        contrato_plurianual = 'SI' as es_plurianual,
        credito_externo = 'SI' as es_credito_externo,
        caso_fortuito,
        convenio_modificatorio = 'SI' as tiene_convenio_modificatorio,
        estatus_contrato,
        tipo_contrato,

        -- Fechas. El inicio y el fin llegan como dd/mm/aaaa; las demás como
        -- aaaa-mm-dd hh:mm:ss. Un año fuera de rango (hay un "0222") es un
        -- error de captura y queda como nulo.
        case
            when year(try_strptime(fecha_inicio, '%d/%m/%Y')) between 2000 and 2100
                then try_strptime(fecha_inicio, '%d/%m/%Y')::date
        end as fecha_inicio,
        case
            when year(try_strptime(fecha_fin, '%d/%m/%Y')) between 2000 and 2100
                then try_strptime(fecha_fin, '%d/%m/%Y')::date
        end as fecha_fin,
        try_strptime(fecha_publicacion, '%Y-%m-%d %H:%M:%S') as fecha_publicacion,
        try_strptime(fecha_fallo, '%Y-%m-%d %H:%M:%S') as fecha_fallo,
        try_strptime(fecha_firma, '%Y-%m-%d %H:%M:%S') as fecha_firma,
        fecha_inicio as fecha_inicio_original,

        -- Importe
        try_cast(importe_drc as double) as importe,
        upper(trim(moneda)) as moneda,

        -- Quién compró
        orden_gobierno,
        clave_ramo,
        ramo,
        tipo_institucion,
        trim(clave_institucion) as clave_institucion,
        siglas_institucion,
        institucion,
        trim(clave_uc) as clave_uc,
        nombre_uc,

        -- A quién. El RFC de una empresa tiene 12 caracteres y el de una
        -- persona física 13. Los proveedores extranjeros traen una clave de
        -- 14 que asigna la plataforma.
        regexp_replace(trim(proveedor), '\s+', ' ', 'g') as proveedor,
        case length(trim(rfc))
            when 12 then 'moral'
            when 13 then 'fisica'
            else 'extranjero'
        end as tipo_persona,
        pais_empresa,
        nacionalidad_proveedor,
        estratificacion,

        -- Origen
        origen as plataforma_origen,
        url_anuncio,
        -- El año del archivo es el año de inicio del contrato según la fuente.
        cast(right(archivo, 4) as integer) as anio_archivo,
        archivo as archivo_origen,
        fecha_ingesta,
        ingerido_en
    from bronze

)

select *
from tipadas
-- La fuente repite algunas filas idénticas, y un contrato podría aparecer en
-- dos archivos si cambia su año de inicio. Queda una fila por contrato y
-- proveedor: la de la ingesta más reciente.
qualify row_number() over (
    partition by codigo_contrato, rfc
    order by ingerido_en desc, fecha_publicacion desc nulls last, archivo_origen desc
) = 1
