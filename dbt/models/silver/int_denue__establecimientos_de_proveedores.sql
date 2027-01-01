-- Intermedio: el cruce del DENUE con los proveedores de ComprasMX. Una fila
-- por establecimiento que pertenece a un proveedor.
--
-- Las dos fuentes no comparten llave: ComprasMX identifica al proveedor por RFC
-- y el DENUE no publica el RFC. Lo único en común es la razón social, así que
-- el cruce es por nombre, con dos reglas:
--
--   exacta                     la misma razón social después de normalizarla
--                              (mayúsculas, sin acentos ni puntuación, siglas
--                              juntas).
--   forma_juridica_incompleta  la misma razón social, salvo que a una de las
--                              dos fuentes le falta el final de la forma
--                              jurídica ("SA" contra "SA DE CV"). Pasa porque en
--                              ComprasMX algunos nombres llegan cortados y el DENUE
--                              se captura en campo. Solo se usa si el
--                              proveedor no tuvo ninguna coincidencia exacta.
--
-- No se aceptan formas jurídicas distintas ("SA DE CV" contra "SC"): pueden ser
-- dos empresas. Tampoco hay comparación aproximada; eso queda para la etapa de
-- resolución de entidades.
--
-- Privacidad: solo participan personas morales. Los proveedores que son
-- personas físicas quedan fuera desde la primera línea, y el DENUE tampoco
-- publica razón social de negocios de personas físicas. El nombre comercial
-- del establecimiento no se usa para cruzar.
--
-- Si un nombre corresponde a más de un proveedor (dos RFC con la misma razón
-- social) no se cruza con ninguno: es preferible perder la coincidencia que
-- atribuir establecimientos a la empresa equivocada.

with proveedores as (

    select proveedor_id, nombre_normalizado, nombre_sin_forma_juridica
    from {{ ref('int_comprasmx__proveedores') }}
    where tipo_persona = 'moral'
        and nombre_normalizado is not null

),

nombres_exactos as (

    select nombre_normalizado, any_value(proveedor_id) as proveedor_id
    from proveedores
    group by nombre_normalizado
    having count(*) = 1

),

nombres_sin_forma as (

    select
        nombre_sin_forma_juridica,
        any_value(proveedor_id) as proveedor_id,
        any_value(nombre_normalizado) as nombre_normalizado
    from proveedores
    where nombre_sin_forma_juridica is not null
    group by nombre_sin_forma_juridica
    -- Único entre todos los proveedores, y con forma jurídica en ComprasMX.
    having count(*) = 1 and any_value(nombre_normalizado) <> nombre_sin_forma_juridica

),

establecimientos as (

    select
        establecimiento_id,
        {{ normalizar_razon_social('razon_social') }} as razon_social_normalizada
    from {{ ref('stg_denue__establecimientos') }}
    where razon_social is not null

),

exactas as (

    select
        establecimientos.establecimiento_id,
        nombres_exactos.proveedor_id,
        'exacta' as tipo_coincidencia
    from establecimientos
    inner join nombres_exactos
        on establecimientos.razon_social_normalizada = nombres_exactos.nombre_normalizado

),

incompletas as (

    select
        candidatos.establecimiento_id,
        nombres_sin_forma.proveedor_id,
        'forma_juridica_incompleta' as tipo_coincidencia
    from (
        select
            establecimiento_id,
            razon_social_normalizada,
            {{ sin_forma_juridica('razon_social_normalizada') }} as razon_social_sin_forma
        from establecimientos
    ) as candidatos
    -- Primero se juntan por el nombre sin forma jurídica, que es una igualdad
    -- y por eso es rápido; después se exige que un nombre sea el otro más un
    -- final ("X SA" y "X SA DE CV").
    inner join nombres_sin_forma
        on candidatos.razon_social_sin_forma = nombres_sin_forma.nombre_sin_forma_juridica
    where candidatos.razon_social_normalizada <> candidatos.razon_social_sin_forma
        and (
            starts_with(
                candidatos.razon_social_normalizada, nombres_sin_forma.nombre_normalizado || ' '
            )
            or starts_with(
                nombres_sin_forma.nombre_normalizado, candidatos.razon_social_normalizada || ' '
            )
        )
        and nombres_sin_forma.proveedor_id not in (select proveedor_id from exactas)

)

select * from exactas
union all
select * from incompletas
