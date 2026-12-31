# Planes de prueba sin proyecto de Google Cloud: el proveedor es falso.
#
#   terraform init -backend=false && terraform test

mock_provider "google" {
  mock_resource "google_service_account" {
    defaults = {
      email  = "datos-mx-publicador@mi-proyecto.iam.gserviceaccount.com"
      member = "serviceAccount:datos-mx-publicador@mi-proyecto.iam.gserviceaccount.com"
      name   = "projects/mi-proyecto/serviceAccounts/datos-mx-publicador@mi-proyecto.iam.gserviceaccount.com"
    }
  }

  mock_resource "google_iam_workload_identity_pool" {
    defaults = {
      name = "projects/123456789/locations/global/workloadIdentityPools/datos-mx-aws"
    }
  }

  mock_resource "google_iam_workload_identity_pool_provider" {
    defaults = {
      name = "projects/123456789/locations/global/workloadIdentityPools/datos-mx-aws/providers/aws-airflow"
    }
  }
}

variables {
  proyecto = "mi-proyecto"
}

run "sin_aws_solo_bigquery" {
  command = apply

  assert {
    condition     = length(google_iam_workload_identity_pool.aws) == 0
    error_message = "Sin cuenta de AWS no debe crearse la federación."
  }

  assert {
    condition     = output.credenciales_aws == ""
    error_message = "Sin AWS no hay archivo de credenciales."
  }

  assert {
    condition     = google_bigquery_dataset.gold.default_table_expiration_ms == null
    error_message = "Por omisión las tablas no expiran."
  }

  assert {
    condition     = length(google_bigquery_dataset_iam_member.lectura_publica) == 0
    error_message = "Por omisión el dataset es privado."
  }
}

run "con_aws_se_federa_solo_el_rol_de_la_maquina" {
  command = apply

  variables {
    aws_cuenta             = "123456789012"
    dias_expiracion_tablas = 60
  }

  assert {
    condition     = google_iam_workload_identity_pool_provider.aws[0].attribute_condition == "attribute.aws_role == 'datos-mx-airflow'"
    error_message = "Solo el rol de la máquina puede usar la federación."
  }

  assert {
    condition     = google_service_account_iam_member.aws_usa_publicador[0].member == "principalSet://iam.googleapis.com/projects/123456789/locations/global/workloadIdentityPools/datos-mx-aws/attribute.aws_role/datos-mx-airflow"
    error_message = "El permiso debe limitarse al rol de la máquina."
  }

  assert {
    condition     = jsondecode(output.credenciales_aws).audience == "//iam.googleapis.com/projects/123456789/locations/global/workloadIdentityPools/datos-mx-aws/providers/aws-airflow"
    error_message = "La audiencia debe apuntar al proveedor de AWS."
  }

  assert {
    condition     = google_bigquery_dataset.gold.default_table_expiration_ms == 5184000000
    error_message = "60 días son 5,184,000,000 ms."
  }
}
