variable "nombre" {
  description = "Prefijo para nombrar los recursos."
  type        = string
  default     = "datos-mx"
}

variable "region" {
  description = <<-EOT
    Región de AWS. Con el registro nuevo de AWS no se elige: la asignan según tu
    país, y para México es us-east-2 (Ohio). Confírmala en AWS Settings antes de
    aplicar.
  EOT
  type        = string
  default     = "us-east-2"
}

variable "tipo_instancia" {
  description = <<-EOT
    Tipo de máquina. El plan gratuito solo deja lanzar los tipos "elegibles":
    t3.micro, t3.small, t4g.micro, t4g.small, c7i-flex.large (4 GB) y
    m7i-flex.large (8 GB). Los t4g son ARM: si eliges uno, cambia también
    arquitectura a "arm64". Revisa la lista de tu cuenta con:
    aws ec2 describe-instance-types --filters Name=free-tier-eligible,Values=true
  EOT
  type        = string
  default     = "m7i-flex.large"
}

variable "arquitectura" {
  description = "Arquitectura de la máquina: x86_64 o arm64."
  type        = string
  default     = "x86_64"

  validation {
    condition     = contains(["x86_64", "arm64"], var.arquitectura)
    error_message = "La arquitectura debe ser x86_64 o arm64."
  }
}

variable "disco_gb" {
  description = "Tamaño del disco de la máquina en GB. Se cobra aunque esté apagada."
  type        = number
  default     = 30
}

variable "siempre_encendida" {
  description = <<-EOT
    false: la máquina se enciende y se apaga sola cada día (ver las dos
    variables siguientes). true: queda encendida todo el día, lo que con una
    m7i-flex.large cuesta unos 70 USD al mes y agota los créditos en semanas.
  EOT
  type        = bool
  default     = false
}

variable "hora_encendido" {
  description = "Cuándo se enciende la máquina, en formato cron de EventBridge y hora de la Ciudad de México."
  type        = string
  default     = "cron(30 12 * * ? *)"
}

variable "hora_apagado" {
  description = "Cuándo se apaga la máquina. Debe ser después de la última tarea del día."
  type        = string
  default     = "cron(0 15 * * ? *)"
}

variable "zona_horaria" {
  description = "Zona horaria de los horarios de encendido y apagado."
  type        = string
  default     = "America/Mexico_City"
}

variable "repositorio_github" {
  description = "Repositorio público con el código, como dueño/nombre."
  type        = string
  default     = "daduke1/datos-mx-dashboard"
}

variable "rama" {
  description = "Rama que la máquina descarga en cada arranque."
  type        = string
  default     = "main"
}

variable "correo_alertas" {
  description = "Correo para los avisos de gasto. Va en terraform.tfvars, que no se sube a git. Vacío: sin avisos."
  type        = string
  default     = ""
}

variable "presupuesto_mensual_usd" {
  description = "Gasto mensual esperado, antes de créditos. Los avisos salen al 50, 80 y 100 por ciento."
  type        = number
  default     = 20
}

variable "permitir_borrar_datos" {
  description = "true deja que terraform destroy borre los buckets aunque tengan archivos."
  type        = bool
  default     = false
}
