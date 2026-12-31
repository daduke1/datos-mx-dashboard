variable "proyecto" {
  description = "Identificador del proyecto de Google Cloud (no el nombre ni el número)."
  type        = string
}

variable "dataset" {
  description = "Nombre del dataset de BigQuery donde se publica la capa gold."
  type        = string
  default     = "datos_mx_gold"
}

variable "ubicacion" {
  description = "Ubicación del dataset. La cuota gratuita aplica en cualquiera; US es la más común."
  type        = string
  default     = "US"
}

variable "dias_expiracion_tablas" {
  description = <<-EOT
    Días que vive una tabla antes de borrarse sola. null: no expiran.
    Un proyecto sin cuenta de facturación (sandbox de BigQuery) obliga a 60
    días: en ese caso pon 60 aquí. La corrida diaria vuelve a crear las tablas,
    así que solo se pierden si el pipeline deja de correr dos meses.
  EOT
  type        = number
  default     = null
}

variable "dataset_publico" {
  description = "true deja que cualquier persona con cuenta de Google consulte el dataset. Las consultas se cobran a quien las hace, no a ti."
  type        = bool
  default     = false
}

variable "aws_cuenta" {
  description = "Número de la cuenta de AWS (salida cuenta_aws de infra/aws). Vacío: todavía no hay AWS y no se crea la federación."
  type        = string
  default     = ""
}

variable "aws_rol" {
  description = "Nombre del rol de la máquina de Airflow en AWS (salida rol_airflow de infra/aws)."
  type        = string
  default     = "datos-mx-airflow"
}
