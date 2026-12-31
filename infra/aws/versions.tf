terraform {
  required_version = ">= 1.10"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.75"
    }
  }

  # El estado se guarda en tu máquina (archivo terraform.tfstate, fuera de git).
  # Para un proyecto de una persona y seis meses es suficiente. Con un equipo
  # iría en un bucket de S3 con bloqueo.
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Proyecto   = var.nombre
      Gestionado = "terraform"
    }
  }
}

data "aws_caller_identity" "actual" {}

locals {
  cuenta = data.aws_caller_identity.actual.account_id
  # Los parámetros de configuración de la máquina viven bajo este prefijo.
  prefijo_parametros = "/${var.nombre}"
}
