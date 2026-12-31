terraform {
  required_version = ">= 1.10"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 8.12"
    }
  }

  # Estado local, igual que en infra/aws.
}

provider "google" {
  project = var.proyecto
}
