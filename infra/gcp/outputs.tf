output "proyecto" {
  description = "Proyecto de Google Cloud. Va en la variable DATOS_MX_BQ_PROJECT."
  value       = var.proyecto
}

output "dataset" {
  description = "Dataset de BigQuery. Va en la variable DATOS_MX_BQ_DATASET."
  value       = google_bigquery_dataset.gold.dataset_id
}

output "cuenta_de_servicio" {
  description = "Cuenta de servicio que escribe en BigQuery."
  value       = google_service_account.publicador.email
}

output "credenciales_aws" {
  description = "Configuración de federación para la máquina de AWS. Vacío si todavía no hay AWS."
  value       = local.credenciales_aws == null ? "" : jsonencode(local.credenciales_aws)
}

output "consulta_de_ejemplo" {
  description = "Para probar el dataset desde la consola de BigQuery."
  value       = "SELECT * FROM `${var.proyecto}.${google_bigquery_dataset.gold.dataset_id}.rpt_indicadores_recientes`"
}
