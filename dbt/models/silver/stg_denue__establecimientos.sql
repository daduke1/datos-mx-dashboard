-- Silver: los establecimientos del DENUE tipados, de la edición más reciente.
--
-- Bronze trae todas las columnas como texto. Aquí se eligen las que se usan y
-- se convierten. No hace falta quitar duplicados: el DENUE es una foto
-- completa por edición y su ID es único dentro de ella (hay un test).
--
-- Se dejan fuera el teléfono, el correo y la página web: son datos de contacto
-- que el proyecto no necesita para analizar a los proveedores.

with bronze as (

    select * from {{ denue_establecimientos_bronze() }}

),

sectores as (

    select * from {{ ref('scian_sectores') }}

)

select
    cast(bronze.id as bigint) as establecimiento_id,
    trim(bronze.nom_estab) as nombre_establecimiento,
    -- El INEGI solo publica la razón social de las personas morales. Si el
    -- negocio es de una persona física, el dato viene vacío.
    nullif(trim(bronze.raz_social), '') as razon_social,

    -- Qué hace. El código de actividad es del SCIAN 2018, a seis dígitos.
    bronze.codigo_act as codigo_actividad,
    trim(bronze.nombre_act) as actividad,
    sectores.sector,
    sectores.sector_nombre,

    -- Qué tan grande es. La fuente da rangos de personal ocupado, no el número.
    case trim(bronze.per_ocu)
        when '0 a 5 personas' then 1
        when '6 a 10 personas' then 2
        when '11 a 30 personas' then 3
        when '31 a 50 personas' then 4
        when '51 a 100 personas' then 5
        when '101 a 250 personas' then 6
        when '251 y más personas' then 7
    end as estrato_personal_orden,
    trim(bronze.per_ocu) as estrato_personal,

    -- Dónde está
    bronze.cve_ent as cve_entidad,
    trim(bronze.entidad) as entidad,
    bronze.cve_mun as cve_municipio,
    trim(bronze.municipio) as municipio,
    trim(bronze.localidad) as localidad,
    bronze.cod_postal as codigo_postal,
    try_cast(bronze.latitud as double) as latitud,
    try_cast(bronze.longitud as double) as longitud,
    trim(bronze.tipounieco) as tipo_unidad,

    -- Mes en que el negocio entró al directorio. No es la edición.
    try_strptime(bronze.fecha_alta, '%Y-%m')::date as fecha_alta,

    -- Origen
    bronze.edicion,
    bronze.archivo as archivo_origen,
    bronze.ingerido_en
from bronze
left join sectores on left(bronze.codigo_act, 2) = sectores.prefijo
