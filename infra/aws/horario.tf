# Encendido y apagado diario de la máquina.
#
# Una máquina del plan gratuito con 8 GB cuesta unos 70 USD al mes encendida
# todo el día: los 100 USD de crédito durarían seis semanas. El pipeline
# trabaja menos de una hora diaria, así que la máquina se enciende un rato
# antes de la primera tarea y se apaga después de la última. Apagada solo se
# cobra el disco.
#
# Para dejarla siempre encendida: siempre_encendida = true.

data "aws_iam_policy_document" "asumir_scheduler" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["scheduler.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.cuenta]
    }
  }
}

data "aws_iam_policy_document" "horario" {
  statement {
    sid       = "EncenderYApagarSoloEstaMaquina"
    actions   = ["ec2:StartInstances", "ec2:StopInstances"]
    resources = [aws_instance.airflow.arn]
  }
}

resource "aws_iam_role" "horario" {
  count = var.siempre_encendida ? 0 : 1

  name               = "${var.nombre}-horario"
  description        = "Deja que EventBridge Scheduler encienda y apague la maquina"
  assume_role_policy = data.aws_iam_policy_document.asumir_scheduler.json
}

resource "aws_iam_role_policy" "horario" {
  count = var.siempre_encendida ? 0 : 1

  name   = "encender-y-apagar"
  role   = aws_iam_role.horario[0].id
  policy = data.aws_iam_policy_document.horario.json
}

resource "aws_scheduler_schedule" "encender" {
  count = var.siempre_encendida ? 0 : 1

  name                         = "${var.nombre}-encender"
  description                  = "Enciende la maquina de Airflow"
  schedule_expression          = var.hora_encendido
  schedule_expression_timezone = var.zona_horaria

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = "arn:aws:scheduler:::aws-sdk:ec2:startInstances"
    role_arn = aws_iam_role.horario[0].arn
    input    = jsonencode({ InstanceIds = [aws_instance.airflow.id] })
  }
}

resource "aws_scheduler_schedule" "apagar" {
  count = var.siempre_encendida ? 0 : 1

  name                         = "${var.nombre}-apagar"
  description                  = "Apaga la maquina de Airflow"
  schedule_expression          = var.hora_apagado
  schedule_expression_timezone = var.zona_horaria

  flexible_time_window {
    mode = "OFF"
  }

  target {
    arn      = "arn:aws:scheduler:::aws-sdk:ec2:stopInstances"
    role_arn = aws_iam_role.horario[0].arn
    input    = jsonencode({ InstanceIds = [aws_instance.airflow.id] })
  }
}
