-- Privacidad: en gold no debe quedar ningún RFC de persona física (13
-- caracteres). Falla si alguno se cuela.

select proveedor_id, tipo_persona
from {{ ref('dim_proveedores') }}
where (tipo_persona = 'fisica' and rfc is not null)
    or length(rfc) = 13
