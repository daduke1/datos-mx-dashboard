-- Gold: una fila por contrato y proveedor, con el importe llevado a pesos y a
-- pesos constantes para poder comparar años distintos.
--
--   importe            lo que dice el contrato, en su moneda
--   importe_mxn        en pesos: los dólares se convierten con el FIX del día
--                      de inicio del contrato
--   importe_mxn_real   en pesos del último mes con INPC publicado, para quitar
--                      el efecto de la inflación

with contratos as (

    select * from {{ ref('stg_comprasmx__contratos') }}

),

fix as (

    select hechos.fecha, hechos.valor
    from {{ ref('fct_series_economicas') }} as hechos
    inner join {{ ref('dim_series') }} as series using (serie_id)
    where series.clave = 'fix'

),

inpc as (

    -- Mensual, fechado el día 1 de cada mes.
    select hechos.fecha as mes, hechos.valor
    from {{ ref('fct_series_economicas') }} as hechos
    inner join {{ ref('dim_series') }} as series using (serie_id)
    where series.clave = 'inpc'

),

convertidos as (

    select
        contratos.*,
        -- ASOF JOIN: el dato más reciente que no pase de la fecha de inicio.
        -- El FIX no se publica en fin de semana ni en días festivos, y el INPC
        -- del mes en curso tarda semanas en salir.
        -- Si el dato encontrado es demasiado viejo (más de 10 días para el FIX
        -- o más de 3 meses para el INPC) no se usa: significa que falta cargar
        -- historia de Banxico, y es mejor un nulo que un número engañoso.
        case when contratos.fecha_inicio - fix.fecha <= 10 then fix.fecha end as fecha_fix,
        case when contratos.fecha_inicio - fix.fecha <= 10 then fix.valor end as tipo_cambio_fix,
        case
            when date_diff('month', inpc.mes, contratos.fecha_inicio) <= 3 then inpc.mes
        end as mes_inpc,
        case
            when date_diff('month', inpc.mes, contratos.fecha_inicio) <= 3 then inpc.valor
        end as inpc
    from contratos
    asof left join fix on contratos.fecha_inicio >= fix.fecha
    asof left join inpc on contratos.fecha_inicio >= inpc.mes

),

en_pesos as (

    select
        *,
        case moneda
            when 'MXN' then importe
            when 'USD' then importe * tipo_cambio_fix
            -- Euros, libras, yenes y dólares canadienses (0.04% de los
            -- contratos) quedan sin convertir: el FIX solo es peso-dólar.
        end as importe_mxn,
        (select max(mes) from inpc) as mes_base_inpc,
        (select max_by(valor, mes) from inpc) as inpc_base
    from convertidos

)

select
    md5(codigo_contrato || '|' || rfc) as contrato_id,
    codigo_contrato,
    codigo_expediente,
    numero_procedimiento,
    md5(rfc) as proveedor_id,
    md5(clave_institucion || '|' || clave_uc) as dependencia_id,

    titulo_contrato,
    tipo_contratacion,
    ley,
    tipo_procedimiento,
    -- Las más de 60 variantes de la fuente, reducidas a las que importan para
    -- preguntar cuánto se compra con competencia y cuánto sin ella.
    case
        when tipo_procedimiento like 'LICITACIÓN PÚBLICA%' then 'Licitación pública'
        when tipo_procedimiento like 'INVITACIÓN A CUANDO MENOS 3%' then 'Invitación a tres'
        when tipo_procedimiento like 'ADJUDICACIÓN DIRECTA%' then 'Adjudicación directa'
        when tipo_procedimiento like '%ENTRE ENTES PÚBLICOS%' then 'Entre entes públicos'
        else 'Otro o sin dato'
    end as grupo_procedimiento,
    caracter_procedimiento,
    es_compra_consolidada,
    es_plurianual,
    estatus_contrato,

    fecha_inicio,
    fecha_fin,
    fecha_publicacion,
    fecha_firma,
    anio_archivo as anio,

    importe,
    moneda,
    tipo_cambio_fix,
    fecha_fix,
    importe_mxn,
    inpc,
    mes_inpc,
    inpc_base,
    mes_base_inpc,
    importe_mxn * inpc_base / inpc as importe_mxn_real,

    url_anuncio,
    ingerido_en
from en_pesos
