# Planes de prueba sin cuenta de AWS: el proveedor se sustituye por uno falso.
# Revisa que la configuración completa se pueda evaluar (plantillas, conteos,
# referencias) y las decisiones que no deben cambiar por accidente.
#
#   terraform init -backend=false && terraform test

mock_provider "aws" {
  mock_data "aws_caller_identity" {
    defaults = {
      account_id = "123456789012"
    }
  }

  mock_data "aws_availability_zones" {
    defaults = {
      names = ["us-east-2a", "us-east-2b"]
    }
  }

  mock_data "aws_iam_policy_document" {
    defaults = {
      json = "{\"Version\":\"2012-10-17\",\"Statement\":[]}"
    }
  }

  mock_data "aws_ssm_parameter" {
    defaults = {
      insecure_value = "ami-0123456789abcdef0"
    }
  }

  mock_resource "aws_instance" {
    defaults = {
      id  = "i-0123456789abcdef0"
      arn = "arn:aws:ec2:us-east-2:123456789012:instance/i-0123456789abcdef0"
    }
  }

  mock_resource "aws_iam_role" {
    defaults = {
      arn = "arn:aws:iam::123456789012:role/datos-mx-ejemplo"
    }
  }

  mock_resource "aws_iam_openid_connect_provider" {
    defaults = {
      arn = "arn:aws:iam::123456789012:oidc-provider/token.actions.githubusercontent.com"
    }
  }

  mock_resource "aws_cloudfront_distribution" {
    defaults = {
      arn         = "arn:aws:cloudfront::123456789012:distribution/E123EXAMPLE"
      domain_name = "d123example.cloudfront.net"
    }
  }

  mock_resource "aws_s3_bucket" {
    defaults = {
      arn = "arn:aws:s3:::datos-mx-ejemplo"
    }
  }
}

run "por_omision_cabe_en_el_plan_gratuito" {
  command = apply

  assert {
    condition     = contains(["t3.micro", "t3.small", "t4g.micro", "t4g.small", "c7i-flex.large", "m7i-flex.large"], aws_instance.airflow.instance_type)
    error_message = "El tipo de máquina por omisión debe ser elegible en el plan gratuito."
  }

  assert {
    condition     = length(aws_scheduler_schedule.encender) == 1 && length(aws_scheduler_schedule.apagar) == 1
    error_message = "Por omisión la máquina debe encenderse y apagarse sola."
  }

  assert {
    condition     = aws_scheduler_schedule.apagar[0].schedule_expression_timezone == "America/Mexico_City"
    error_message = "Los horarios van en hora de la Ciudad de México."
  }

  assert {
    condition     = aws_instance.airflow.metadata_options[0].http_tokens == "required"
    error_message = "La máquina debe exigir IMDSv2."
  }

  assert {
    condition     = aws_s3_bucket.lago.bucket == "datos-mx-lago-123456789012"
    error_message = "El bucket del lago lleva el número de cuenta en el nombre."
  }

  assert {
    condition     = aws_s3_bucket_public_access_block.lago.restrict_public_buckets && aws_s3_bucket_public_access_block.dashboard.restrict_public_buckets
    error_message = "Ningún bucket debe quedar público."
  }

  assert {
    condition     = output.dashboard_url == "https://d123example.cloudfront.net"
    error_message = "La dirección del dashboard sale de CloudFront."
  }

  assert {
    condition     = length(aws_budgets_budget.mensual.notification) == 0
    error_message = "Sin correo no debe haber avisos."
  }
}

run "siempre_encendida_quita_los_horarios" {
  command = plan

  variables {
    siempre_encendida = true
    correo_alertas    = "alguien@ejemplo.com"
  }

  assert {
    condition     = length(aws_scheduler_schedule.encender) == 0 && length(aws_iam_role.horario) == 0
    error_message = "Con siempre_encendida no debe haber horarios."
  }

  assert {
    condition     = length(aws_budgets_budget.mensual.notification) == 3
    error_message = "Con correo debe haber tres avisos de gasto."
  }
}
