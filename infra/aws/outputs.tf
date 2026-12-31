output "dashboard_url" {
  description = "Dirección pública del dashboard."
  value       = "https://${aws_cloudfront_distribution.dashboard.domain_name}"
}

output "instancia_id" {
  description = "Identificador de la máquina de Airflow."
  value       = aws_instance.airflow.id
}

output "bucket_lago" {
  description = "Bucket donde se respalda bronze."
  value       = aws_s3_bucket.lago.bucket
}

output "bucket_dashboard" {
  description = "Bucket de la página estática."
  value       = aws_s3_bucket.dashboard.bucket
}

output "cuenta_aws" {
  description = "Número de cuenta. Va en infra/gcp/terraform.tfvars."
  value       = local.cuenta
}

output "rol_airflow" {
  description = "Nombre del rol de la máquina. Va en infra/gcp/terraform.tfvars."
  value       = aws_iam_role.airflow.name
}

output "rol_despliegue_arn" {
  description = "Rol para GitHub Actions. Va en la variable AWS_ROLE_ARN del repositorio."
  value       = aws_iam_role.despliegue.arn
}

output "prefijo_parametros" {
  description = "Prefijo de Parameter Store donde se cargan tokens y configuración."
  value       = local.prefijo_parametros
}

output "entrar_a_airflow" {
  description = "Abre un túnel a la interfaz de Airflow en http://localhost:8080."
  value       = "aws ssm start-session --region ${var.region} --target ${aws_instance.airflow.id} --document-name AWS-StartPortForwardingSession --parameters portNumber=8080,localPortNumber=8080"
}
