# BigQuery para publicar la capa gold, y la identidad con la que escribe el pipeline.

locals {
  con_aws = var.aws_cuenta != ""
}

resource "google_project_service" "apis" {
  for_each = toset([
    "bigquery.googleapis.com",
    "iam.googleapis.com",
    "iamcredentials.googleapis.com",
    "sts.googleapis.com",
  ])

  service = each.value
  # Al destruir no se apagan las APIs: otro recurso del proyecto podría usarlas.
  disable_on_destroy = false
}

resource "google_bigquery_dataset" "gold" {
  dataset_id  = var.dataset
  location    = var.ubicacion
  description = "Capa gold de Datos México: series económicas y contratos públicos listos para consultar. Fuentes: Banco de México e INEGI. Se reemplaza en cada corrida del pipeline."

  default_table_expiration_ms = var.dias_expiracion_tablas == null ? null : var.dias_expiracion_tablas * 24 * 60 * 60 * 1000

  # Las tablas las crea el pipeline, no Terraform: no se borran con destroy.
  delete_contents_on_destroy = false

  depends_on = [google_project_service.apis]
}

# --- Quién escribe ----------------------------------------------------------
# Una cuenta de servicio con lo mínimo: escribir en este dataset y lanzar
# trabajos de carga. No puede tocar ningún otro dataset del proyecto.

resource "google_service_account" "publicador" {
  account_id   = "datos-mx-publicador"
  display_name = "Publica la capa gold de Datos México"

  depends_on = [google_project_service.apis]
}

resource "google_bigquery_dataset_iam_member" "publicador_escribe" {
  dataset_id = google_bigquery_dataset.gold.dataset_id
  role       = "roles/bigquery.dataEditor"
  member     = google_service_account.publicador.member
}

resource "google_project_iam_member" "publicador_trabajos" {
  project = var.proyecto
  role    = "roles/bigquery.jobUser"
  member  = google_service_account.publicador.member
}

resource "google_bigquery_dataset_iam_member" "lectura_publica" {
  count = var.dataset_publico ? 1 : 0

  dataset_id = google_bigquery_dataset.gold.dataset_id
  role       = "roles/bigquery.dataViewer"
  member     = "allAuthenticatedUsers"
}

# --- Federación con AWS -----------------------------------------------------
# La máquina de AWS no guarda ninguna llave de Google. Presenta su identidad
# de AWS (el rol de la máquina), Google la verifica contra AWS y le presta la
# cuenta de servicio por una hora. Solo ese rol de esa cuenta puede hacerlo.

resource "google_iam_workload_identity_pool" "aws" {
  count = local.con_aws ? 1 : 0

  workload_identity_pool_id = "datos-mx-aws"
  display_name              = "Datos México desde AWS"

  depends_on = [google_project_service.apis]
}

resource "google_iam_workload_identity_pool_provider" "aws" {
  count = local.con_aws ? 1 : 0

  workload_identity_pool_id          = google_iam_workload_identity_pool.aws[0].workload_identity_pool_id
  workload_identity_pool_provider_id = "aws-airflow"
  display_name                       = "Cuenta de AWS del proyecto"

  attribute_mapping = {
    "google.subject"     = "assertion.arn"
    "attribute.aws_role" = "assertion.arn.extract('assumed-role/{role}/')"
  }
  attribute_condition = "attribute.aws_role == '${var.aws_rol}'"

  aws {
    account_id = var.aws_cuenta
  }
}

resource "google_service_account_iam_member" "aws_usa_publicador" {
  count = local.con_aws ? 1 : 0

  service_account_id = google_service_account.publicador.name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.aws[0].name}/attribute.aws_role/${var.aws_rol}"
}

locals {
  # Archivo que lee la biblioteca de Google en la máquina de AWS. No contiene
  # secretos: solo dice a quién pedirle la identidad y qué cuenta de servicio usar.
  credenciales_aws = !local.con_aws ? null : {
    type                              = "external_account"
    audience                          = "//iam.googleapis.com/${google_iam_workload_identity_pool_provider.aws[0].name}"
    subject_token_type                = "urn:ietf:params:aws:token-type:aws4_request"
    token_url                         = "https://sts.googleapis.com/v1/token"
    service_account_impersonation_url = "https://iamcredentials.googleapis.com/v1/projects/-/serviceAccounts/${google_service_account.publicador.email}:generateAccessToken"
    credential_source = {
      environment_id                 = "aws1"
      region_url                     = "http://169.254.169.254/latest/meta-data/placement/availability-zone"
      url                            = "http://169.254.169.254/latest/meta-data/iam/security-credentials"
      regional_cred_verification_url = "https://sts.{region}.amazonaws.com?Action=GetCallerIdentity&Version=2011-06-15"
      imdsv2_session_token_url       = "http://169.254.169.254/latest/api/token"
    }
  }
}
