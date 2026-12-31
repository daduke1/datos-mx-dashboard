#!/bin/bash
# Deja la máquina lista para trabajar. Corre sola en cada encendido (servicio
# datos-mx de systemd) y también al desplegar. Se puede repetir sin riesgo.
#
#   1. Actualiza el código a la última versión de la rama.
#   2. Trae la configuración y los tokens de Parameter Store.
#   3. Genera, solo la primera vez, los secretos internos de Airflow.
#   4. Construye la imagen y levanta Airflow.
#
# Como la máquina se enciende a diario, un cambio que llega a main queda
# desplegado al día siguiente sin hacer nada más.
set -euo pipefail

BASE="${DATOS_MX_BASE:-/opt/datos-mx}"
RAMA="${DATOS_MX_RAMA:-main}"
PARAMETROS="${DATOS_MX_PARAMETROS:-/datos-mx}"
REPO="$BASE/repo"
export DATOS_MX_BASE="$BASE"

echo "== 1. Código: rama $RAMA"
# Si GitHub no responde, se sigue con el código que ya estaba.
if git -C "$REPO" fetch --depth 1 origin "$RAMA"; then
  git -C "$REPO" reset --hard FETCH_HEAD
else
  echo "AVISO: no se pudo actualizar el código; se usa la versión anterior" >&2
fi
git -C "$REPO" log -1 --format='Versión: %h %s'

echo "== 2. Configuración desde Parameter Store ($PARAMETROS)"
mkdir -p "$BASE/datos" "$BASE/secretos" "$BASE/estado"
aws ssm get-parameters-by-path --path "$PARAMETROS" --recursive --with-decryption --output json \
  | python3 "$REPO/infra/servidor/parametros.py" \
      --prefijo "$PARAMETROS" --env "$BASE/datos-mx.env" --archivos "$BASE/secretos"

echo "== 3. Secretos internos de Airflow"
if [[ ! -s "$BASE/airflow.env" ]]; then
  # Se generan aquí para que no pasen por Terraform ni por git. Viven en el
  # disco de la máquina, que sobrevive a los apagados.
  umask 077
  {
    echo "POSTGRES_PASSWORD=$(openssl rand -hex 24)"
    echo "AIRFLOW_JWT_SECRET=$(openssl rand -hex 32)"
    echo "AIRFLOW_FERNET_KEY=$(openssl rand -base64 32 | tr '+/' '-_')"
  } > "$BASE/airflow.env"
  echo "Generados."
fi

# Los contenedores corren con el usuario 50000 (airflow) y el grupo 0.
chown -R 50000:0 "$BASE/datos" "$BASE/estado" "$REPO/dashboard"
chown -R root:0 "$BASE/secretos" "$BASE/datos-mx.env"
chmod 750 "$BASE/secretos"

echo "== 4. Imagen y servicios"
docker build --quiet --tag datos-mx-airflow:local --file "$REPO/docker/Dockerfile" "$REPO"
compose=(docker compose --project-name datos-mx --env-file "$BASE/airflow.env"
  --file "$REPO/infra/servidor/docker-compose.yml")

# Máquina nueva con respaldo en S3: se recupera bronze antes de arrancar. La
# siguiente corrida de dbt reconstruye silver y gold desde ahí.
if [[ ! -d "$BASE/datos/bronze" ]] && grep -q '^DATOS_MX_S3_BUCKET=.' "$BASE/datos-mx.env"; then
  echo "Restaurando bronze desde S3"
  "${compose[@]}" run --rm --no-deps --entrypoint datos-mx-nube airflow-scheduler restaurar
fi

"${compose[@]}" up --detach --remove-orphans
"${compose[@]}" ps
echo "== Listo"
