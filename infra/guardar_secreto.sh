#!/bin/bash
# Guarda un token en AWS Parameter Store, cifrado, sin que pase por el
# historial de la terminal ni por git.
#
#   infra/guardar_secreto.sh BANXICO_TOKEN
#
# La máquina lo recibe como variable de entorno la próxima vez que arranque.
set -euo pipefail

nombre="${1:?Uso: infra/guardar_secreto.sh NOMBRE_DE_LA_VARIABLE}"
prefijo="${DATOS_MX_PARAMETROS:-/datos-mx}"

if [[ ! "$nombre" =~ ^[A-Z][A-Z0-9_]*$ ]]; then
  echo "El nombre debe ir en mayúsculas, como BANXICO_TOKEN" >&2
  exit 1
fi

read -r -s -p "Pega el valor de $nombre y presiona Enter (no se muestra): " valor
echo
if [[ -z "$valor" ]]; then
  echo "Valor vacío: no se guardó nada" >&2
  exit 1
fi

# El valor se pasa por un archivo temporal privado, no como argumento, para
# que no aparezca en la lista de procesos.
entrada="$(mktemp)"
trap 'rm -f "$entrada"' EXIT
chmod 600 "$entrada"
printf '%s' "$valor" > "$entrada"

aws ssm put-parameter \
  --name "$prefijo/env/$nombre" \
  --type SecureString \
  --overwrite \
  --value "file://$entrada" \
  --query Version --output text > /dev/null
echo "Guardado en $prefijo/env/$nombre"
