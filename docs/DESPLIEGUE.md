# Despliegue en AWS y BigQuery

Cómo queda el proyecto en la nube, cuánto cuesta, por qué se decidió así y los
pasos para publicarlo. Todo lo de esta guía está en `infra/` como código.

**Estado: preparado, sin desplegar.** Nada de esto se ha aplicado en una cuenta
real. Al final está la lista de lo que se probó sin cuentas y lo que falta
probar el día del despliegue.

## Qué queda desplegado

```
                       AWS (us-east-2)                               Google Cloud
 ┌──────────────────────────────────────────────────────┐    ┌──────────────────────┐
 │  EventBridge Scheduler: enciende 12:30, apaga 15:00  │    │  BigQuery            │
 │                 │                                    │    │  dataset             │
 │                 ▼                                    │    │  datos_mx_gold       │
 │  EC2 (sin puertos de entrada)                        │    │   dim_series         │
 │   Airflow 3 + dbt + DuckDB en Docker Compose   ──────┼───▶│   fct_series_...     │
 │   bronze, silver y gold en su disco                  │    │   rpt_indicadores... │
 │        │                    │                        │    └──────────────────────┘
 │        ▼                    ▼                        │      sin llaves: la máquina
 │  S3 lago (bronze)     S3 dashboard ◀── CloudFront ◀──┼── visitantes (HTTPS)
 │                                                      │
 │  Parameter Store: tokens y configuración             │
 └──────────────────────────────────────────────────────┘
```

| Pieza | Para qué | Dónde está el código |
|---|---|---|
| EC2 `m7i-flex.large` | Corre Airflow, dbt y DuckDB | `infra/aws/computo.tf`, `infra/servidor/` |
| EventBridge Scheduler | Enciende y apaga la máquina cada día | `infra/aws/horario.tf` |
| S3 (lago) | Respaldo de bronze | `infra/aws/almacenamiento.tf` |
| S3 + CloudFront | Dashboard público con HTTPS | `infra/aws/dashboard.tf` |
| Parameter Store | Tokens y configuración de la máquina | `infra/aws/computo.tf`, `infra/guardar_secreto.sh` |
| IAM + OIDC | Permisos de la máquina y de GitHub Actions | `infra/aws/computo.tf`, `infra/aws/github.tf` |
| AWS Budgets | Avisos de gasto por correo | `infra/aws/presupuesto.tf` |
| BigQuery | Capa gold para consultar con SQL | `infra/gcp/main.tf`, `src/datos_mx/nube.py` |

El DAG `publicar_nube` hace las tres copias hacia afuera cada día a las 14:30:
bronze a S3, la página a S3 y gold a BigQuery.

## Cuánto cuesta

Con los valores por omisión, unos **10 USD al mes**: los 100 USD de crédito
alcanzan para los seis meses del plan gratuito, con margen.

| Concepto | Cálculo | USD al mes |
|---|---|---|
| Máquina `m7i-flex.large` (8 GB) | 2.5 horas diarias x 30 días x 0.0958 | 7.20 |
| Disco de 30 GB | 30 x 0.08, se cobra aunque esté apagada | 2.40 |
| Dirección IP pública | 75 horas x 0.005 | 0.40 |
| S3, CloudFront, Scheduler, Parameter Store | Dentro de sus cuotas gratuitas | ~0 |
| BigQuery | Cuota gratuita: 10 GiB y 1 TiB de consultas al mes | 0 |
| **Total** | | **~10** |

La misma máquina encendida todo el día costaría unos 76 USD al mes y agotaría
los créditos en seis semanas.

El precio de la máquina es el que AWS publica para Virginia; no leí la tarifa
de Ohio, que suele ser la misma. Los demás precios vienen de la
[comparación de alojamiento](https://claude.ai/artifact/BgUMLtZm6KH1h7C9Bcu3Wh).

## Lo que cambió frente al plan original

Al revisar las reglas actuales de AWS, tres cosas del plan no se sostenían:

1. **La máquina `t4g.medium` no se puede lanzar en el plan gratuito.** El plan
   solo permite seis tipos: `t3.micro`, `t3.small`, `t4g.micro`, `t4g.small`,
   `c7i-flex.large` y `m7i-flex.large`. Los cuatro primeros tienen 1 o 2 GB,
   poco para Airflow. La de 8 GB cuesta unos 70 USD al mes si no se apaga. Por
   eso la máquina trabaja por ventana diaria.
2. **La región no se elige.** Desde octubre de 2026, el registro nuevo de AWS
   asigna la región según el país: para México es Ohio (`us-east-2`), no la
   región de México. Elegir otra exige activar las "funciones avanzadas", y eso
   obliga a pasar al plan de pago.
3. **Los modelos de dbt no corren tal cual en BigQuery.** Usan funciones propias
   de DuckDB (`read_json`, `asof join`). En vez de mantener dos versiones del
   SQL, DuckDB transforma y BigQuery recibe el resultado (decisión 5).

## Decisiones

Mismo formato que [DECISIONES.md](DECISIONES.md): qué se eligió, por qué y qué
se dejó ir.

### 1. La máquina se enciende solo durante la ventana diaria

EventBridge Scheduler la enciende a las 12:30 y la apaga a las 15:00, hora de
la Ciudad de México. Airflow arranca, corre los DAG del día y se apaga.

- **Por qué:** es lo único que hace caber una máquina de 8 GB en 100 USD. El
  pipeline trabaja menos de una hora al día; pagar las otras 23 no aporta nada.
- **Cómo no se pierden corridas:** con `catchup=False`, Airflow ejecuta al
  arrancar la corrida más reciente que se le haya pasado. Un DAG diario corre
  una vez por encendido aunque su hora caiga fuera de la ventana.
- **A cambio:** la interfaz de Airflow solo está disponible en la ventana o
  cuando enciendes la máquina a mano. Un proceso que dure más de la ventana
  (la carga inicial de ComprasMX, por ejemplo) se lanza a mano después de las
  15:00: la máquina queda encendida hasta el apagado del día siguiente.
- **Para cambiarlo:** `siempre_encendida = true` en `terraform.tfvars`.

### 2. El dashboard vive fuera de la máquina

La página estática se sube a un bucket privado y CloudFront la sirve.

- **Por qué:** la dirección pública no depende de que la máquina esté
  encendida ni sana. CloudFront da HTTPS sin comprar un dominio, y el bucket
  solo acepta lecturas de esa distribución.
- **A cambio:** un cambio tarda hasta cinco minutos en verse, que es lo que
  dura la caché. A cambio de eso no hay que invalidarla en cada corrida.

### 3. Ningún puerto abierto

El grupo de seguridad no tiene reglas de entrada: ni SSH ni el 8080 de Airflow.
A la máquina se entra con Session Manager, que usa tu identidad de AWS, no una
llave SSH que se pueda perder.

- **A cambio:** para ver Airflow hay que abrir un túnel con un comando (está en
  "Operación"). Para un proyecto de una persona es mejor que exponer el login
  de Airflow a internet.

### 4. Ninguna llave guardada

| Quién necesita permiso | Cómo lo obtiene |
|---|---|
| La máquina, para S3 y Parameter Store | Rol de IAM: credenciales temporales |
| La máquina, para BigQuery | Federación de identidades: Google verifica el rol de AWS y presta una cuenta de servicio por una hora |
| GitHub Actions, para desplegar | OIDC: AWS confía en el token de GitHub, solo para la rama `main` de este repositorio |

- **Por qué:** no existe un archivo de llaves que se pueda filtrar, subir a git
  por error o que haya que rotar.
- **A cambio:** más piezas que entender que un archivo JSON con una llave. Es
  también lo que más preguntan en entrevistas de nube.

Los tokens de Banxico y del INEGI sí son secretos. Van cifrados en
Parameter Store y se cargan con `infra/guardar_secreto.sh`, sin pasar por
Terraform, para que no queden en su archivo de estado.

### 5. DuckDB transforma, BigQuery publica

El pipeline no cambia: dbt construye silver y gold en DuckDB. Al final, cada
tabla gold se exporta a Parquet y se carga en BigQuery reemplazando la anterior.

- **Por qué:** un solo SQL que mantener, los tests de dbt corren antes de
  publicar, y los trabajos de carga de BigQuery no cuestan. Quien consulta
  tiene un warehouse de verdad con datos ya probados.
- **Idempotencia:** cada carga reemplaza la tabla completa (`WRITE_TRUNCATE`),
  así que repetirla no duplica filas. Después se compara el número de filas
  cargadas con el de DuckDB y la tarea falla si no coinciden.
- **Sin lista fija:** se publican todas las tablas del esquema `gold`. Las de
  INEGI y ComprasMX aparecerán en BigQuery sin tocar este código.
- **A cambio:** BigQuery no transforma nada. Si el proyecto creciera hasta no
  caber en una máquina, tocaría portar los modelos con `dbt-bigquery`.

### 6. S3 es el respaldo; el disco, la copia de trabajo

El pipeline sigue leyendo y escribiendo bronze en disco. Una tarea sube a S3 lo
nuevo o lo que cambió.

- **Por qué:** no hubo que cambiar la ingesta ni los modelos, y DuckDB lee más
  rápido de disco. Si la máquina se pierde, `datos-mx-nube restaurar` baja
  bronze y dbt reconstruye lo demás (decisión 1 de DECISIONES.md).
- **Protección:** el rol de la máquina no puede borrar objetos del bucket.
- **A cambio:** entre la ingesta y el respaldo de las 14:30, lo ingerido ese
  día solo existe en el disco.

### 7. El código se despliega al encender

En cada arranque, la máquina descarga `main`, reconstruye la imagen si cambió y
levanta Airflow (`infra/servidor/arrancar.sh`).

- **Por qué:** con una máquina que se enciende a diario, lo que llega a `main`
  queda desplegado al día siguiente sin ningún paso. El workflow `Desplegar`
  existe para no esperar.
- **A cambio:** lo que esté en `main` es lo que corre. Por eso el CI es
  obligatorio antes de fusionar.

### 8. El estado de Terraform es local

`terraform.tfstate` queda en tu máquina, fuera de git.

- **Por qué:** un bucket de estado con bloqueo resuelve un problema de equipos.
  Aquí aplica una sola persona.
- **A cambio:** si pierdes ese archivo, Terraform deja de saber qué creó.
  Guárdalo con tus respaldos.

## Paso a paso

Necesitas [Terraform](https://developer.hashicorp.com/terraform/install), la
[CLI de AWS](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html)
y la [CLI de Google Cloud](https://cloud.google.com/sdk/docs/install).

### A. BigQuery (se puede hacer hoy, sin AWS)

1. Crea un proyecto en [Google Cloud](https://console.cloud.google.com) y copia
   su ID.
2. Aplica la infraestructura:

   ```bash
   gcloud auth application-default login
   cd infra/gcp
   cp terraform.tfvars.example terraform.tfvars   # pon tu ID de proyecto
   terraform init
   terraform apply
   ```

   Si el proyecto no tiene cuenta de facturación, descomenta
   `dias_expiracion_tablas = 60`: BigQuery lo exige en ese modo.
3. Prueba la publicación desde tu máquina, con los datos de ejemplo:

   ```bash
   make demo
   DATOS_MX_BQ_PROJECT=tu-proyecto uv run datos-mx-nube bigquery
   ```

   Deben aparecer las tablas gold en el dataset `datos_mx_gold`.

### B. AWS (cuando el proyecto esté listo para publicarse)

Los seis meses corren desde que creas la cuenta: no la abras antes.

1. Crea la cuenta en el plan gratuito. **No actives las "funciones avanzadas"
   ni pases al plan de pago:** las dos cosas terminan el plan gratuito y no hay
   regreso.
2. En AWS Settings, confirma la región de tu proyecto (debe ser `us-east-2`).
3. Inicia sesión en la terminal con `aws login` y aplica:

   ```bash
   cd infra/aws
   cp terraform.tfvars.example terraform.tfvars   # región y tu correo
   terraform init
   terraform apply
   ```

4. Guarda los tokens. El valor se pega sin mostrarse:

   ```bash
   infra/guardar_secreto.sh BANXICO_TOKEN
   infra/guardar_secreto.sh INEGI_TOKEN
   ```

5. Conecta las dos nubes. Copia `cuenta_aws` y `rol_airflow` de
   `terraform output` a `infra/gcp/terraform.tfvars` y después:

   ```bash
   (cd infra/gcp && terraform apply)
   infra/conectar_bigquery.sh
   ```

6. Reinicia la máquina para que tome la configuración (o espera al siguiente
   encendido):

   ```bash
   aws ec2 reboot-instances --instance-ids "$(cd infra/aws && terraform output -raw instancia_id)"
   ```

7. Carga la historia completa una vez (ver "Operación") y abre la dirección que
   da `terraform output dashboard_url`.
8. Opcional, para el workflow `Desplegar`: en GitHub, crea las variables
   `AWS_ROLE_ARN`, `AWS_REGION` y `AWS_INSTANCE_ID` con las salidas
   `rol_despliegue_arn`, la región e `instancia_id`.

## Operación

```bash
ID="$(cd infra/aws && terraform output -raw instancia_id)"

# Encender fuera de horario. Se apaga sola en el siguiente apagado programado.
aws ec2 start-instances --instance-ids "$ID"

# Ver Airflow en http://localhost:8080 (usuario admin).
$(cd infra/aws && terraform output -raw entrar_a_airflow)

# Abrir una terminal en la máquina.
aws ssm start-session --target "$ID"
```

Dentro de la máquina:

```bash
sudo cat /opt/datos-mx/estado/contrasenas.json        # contraseña de Airflow
sudo journalctl -u datos-mx -n 100                    # qué pasó al arrancar
sudo docker exec datos-mx-airflow-scheduler-1 datos-mx todo --desde 1969-01-01   # historia completa
sudo docker exec datos-mx-airflow-scheduler-1 datos-mx-nube todo                 # publicar ahora
```

Un token nuevo no requiere cambios de infraestructura: se guarda con
`infra/guardar_secreto.sh NOMBRE` y la máquina lo recibe como variable de
entorno en su siguiente arranque.

## Al terminar los seis meses

El plan gratuito cierra la cuenta a los seis meses o al agotarse los créditos.
No cobra nada, pero se pierde lo que haya en AWS. AWS conserva los datos 90
días más, solo recuperables pasando al plan de pago.

Antes de esa fecha:

1. **Baja bronze a tu máquina:** `aws s3 sync s3://<bucket_lago>/bronze data/bronze`.
   Con eso se reconstruye todo.
2. **BigQuery sigue vivo.** No depende de AWS y su cuota gratuita no vence. Sin
   cuenta de facturación las tablas expiran a los 60 días de su última carga;
   con cuenta de facturación (sin salir de la cuota gratuita) no expiran.
3. **El dashboard se muda.** Es una página estática: se puede publicar gratis
   en GitHub Pages con el último `datos.json`. Queda como trabajo pendiente.
4. `terraform destroy` en `infra/aws` deja la cuenta limpia. Los buckets solo
   se borran con `permitir_borrar_datos = true`.

## Qué se probó y qué no

Probado sin cuentas de nube, y repetido en el CI:

- `terraform validate` y `terraform test` en `infra/aws` e `infra/gcp`. Los
  tests planean y aplican la configuración completa contra un proveedor falso
  y revisan lo que no debe cambiar por accidente: tipo de máquina elegible,
  horarios, buckets privados, federación limitada al rol de la máquina.
- La publicación (`tests/test_nube.py`): respaldo y restauración de bronze,
  subida del dashboard y carga de gold, con S3 y BigQuery simulados y DuckDB
  real. Cubren que repetir no duplica y los tipos de dato del Parquet.
- El DAG `publicar_nube` carga en Airflow 3.4.1 y, sin configuración de nube,
  sus tres tareas se saltan.
- El archivo de Docker Compose del servidor es válido y los scripts pasan
  `shellcheck`. El script de Parameter Store tiene sus tests.

Sin probar, porque necesita cuentas reales:

- Que `terraform apply` funcione de principio a fin en una cuenta del plan
  gratuito. Los riesgos que veo: que el plan rechace algún recurso (el
  presupuesto o el proveedor de OIDC), y que la cuenta nueva tenga un límite de
  CPU menor a las 2 que pide la máquina.
- Que Terraform acepte las credenciales de `aws login`, que es como se entra
  a una cuenta del registro nuevo.
- El arranque de la máquina: instalación de Docker, `arrancar.sh` y que los
  contenedores de Airflow queden sanos con Postgres.
- El encendido y apagado programados.
- La federación entre AWS y Google desde dentro de un contenedor.
- La carga real en BigQuery. La parte A de arriba la prueba sin AWS.
- El workflow `Desplegar`.
- Que la memoria alcance para ComprasMX y DENUE en 8 GB.
