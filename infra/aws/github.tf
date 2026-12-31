# Despliegue desde GitHub Actions sin llaves guardadas.
#
# GitHub le entrega a cada corrida un token firmado que dice de qué repositorio
# y rama viene. AWS confía en ese emisor (OIDC) y entrega credenciales que
# duran una hora, solo a la rama indicada de este repositorio. No hay ninguna
# llave de AWS guardada en GitHub que se pueda filtrar.

resource "aws_iam_openid_connect_provider" "github" {
  url            = "https://token.actions.githubusercontent.com"
  client_id_list = ["sts.amazonaws.com"]
}

data "aws_iam_policy_document" "asumir_github" {
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]

    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.github.arn]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:sub"
      values   = ["repo:${var.repositorio_github}:ref:refs/heads/${var.rama}"]
    }
  }
}

data "aws_iam_policy_document" "despliegue" {
  statement {
    sid       = "VerLaMaquina"
    actions   = ["ec2:DescribeInstances", "ssm:DescribeInstanceInformation"]
    resources = ["*"]
  }

  statement {
    sid       = "EncenderYApagarSoloEstaMaquina"
    actions   = ["ec2:StartInstances", "ec2:StopInstances"]
    resources = [aws_instance.airflow.arn]
  }

  statement {
    # Solo puede mandar comandos de shell, y solo a esta máquina.
    sid     = "MandarComandos"
    actions = ["ssm:SendCommand"]
    resources = [
      aws_instance.airflow.arn,
      "arn:aws:ssm:${var.region}::document/AWS-RunShellScript",
    ]
  }

  statement {
    sid       = "LeerElResultado"
    actions   = ["ssm:GetCommandInvocation", "ssm:ListCommandInvocations"]
    resources = ["*"]
  }
}

resource "aws_iam_role" "despliegue" {
  name               = "${var.nombre}-despliegue-github"
  description        = "Rol que asume GitHub Actions para desplegar"
  assume_role_policy = data.aws_iam_policy_document.asumir_github.json
}

resource "aws_iam_role_policy" "despliegue" {
  name   = "desplegar"
  role   = aws_iam_role.despliegue.id
  policy = data.aws_iam_policy_document.despliegue.json
}
