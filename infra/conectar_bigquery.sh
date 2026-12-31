#!/bin/bash
# Le dice a la máquina de AWS dónde está BigQuery y cómo identificarse.
# Copia las salidas de infra/gcp a Parameter Store. No maneja secretos: el
# archivo de credenciales solo describe la federación entre las dos nubes.
#
# Antes: aplicar infra/aws, y después infra/gcp con aws_cuenta y aws_rol.
set -euo pipefail

cd "$(dirname "$0")/gcp"
prefijo="${DATOS_MX_PARAMETROS:-/datos-mx}"

proyecto="$(terraform output -raw proyecto)"
dataset="$(terraform output -raw dataset)"
credenciales="$(terraform output -raw credenciales_aws)"
if [[ -z "$credenciales" ]]; then
  echo "Falta la federación: pon aws_cuenta en infra/gcp/terraform.tfvars y aplica de nuevo" >&2
  exit 1
fi

guardar() {
  aws ssm put-parameter --name "$1" --type String --overwrite --value "$2" \
    --query Version --output text > /dev/null
  echo "Guardado $1"
}

guardar "$prefijo/env/DATOS_MX_BQ_PROJECT" "$proyecto"
guardar "$prefijo/env/DATOS_MX_BQ_DATASET" "$dataset"
guardar "$prefijo/env/GOOGLE_APPLICATION_CREDENTIALS" "/opt/airflow/secretos/gcp-credenciales.json"
guardar "$prefijo/archivos/gcp-credenciales.json" "$credenciales"
echo "Listo. La máquina lo toma en su siguiente arranque."
