# Avisos de gasto por correo.
#
# En el plan gratuito no se cobra nada: al acabarse los créditos, la cuenta se
# cierra. El aviso sirve para enterarse a tiempo de que algo gasta de más.
# Mide el gasto antes de créditos; si los incluyera, siempre marcaría cero.

resource "aws_budgets_budget" "mensual" {
  name         = "${var.nombre}-mensual"
  budget_type  = "COST"
  limit_amount = tostring(var.presupuesto_mensual_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  cost_types {
    include_credit = false
    include_refund = false
  }

  dynamic "notification" {
    for_each = var.correo_alertas == "" ? [] : [50, 80, 100]

    content {
      comparison_operator        = "GREATER_THAN"
      threshold                  = notification.value
      threshold_type             = "PERCENTAGE"
      notification_type          = "ACTUAL"
      subscriber_email_addresses = [var.correo_alertas]
    }
  }
}
