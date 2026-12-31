# La máquina que corre Airflow, dbt y DuckDB con Docker Compose.

# Amazon Linux 2023 más reciente. AWS publica su identificador en un parámetro
# público, así no hay que escribir a mano un AMI distinto por región.
data "aws_ssm_parameter" "al2023" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-${var.arquitectura}"
}

# --- Permisos de la máquina ------------------------------------------------
# La máquina no guarda llaves de AWS. Asume este rol y recibe credenciales
# temporales, con permiso solo para lo que usa.

data "aws_iam_policy_document" "asumir_ec2" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "airflow" {
  name               = "${var.nombre}-airflow"
  description        = "Rol de la maquina de Airflow"
  assume_role_policy = data.aws_iam_policy_document.asumir_ec2.json
}

# Session Manager: entrar a la máquina y recibir comandos sin SSH ni llaves.
resource "aws_iam_role_policy_attachment" "airflow_ssm" {
  role       = aws_iam_role.airflow.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore"
}

data "aws_iam_policy_document" "airflow" {
  statement {
    sid       = "ListarBuckets"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.lago.arn, aws_s3_bucket.dashboard.arn]
  }

  statement {
    # Sin s3:DeleteObject: el respaldo de bronze no se puede borrar desde la máquina.
    sid       = "LeerYEscribirObjetos"
    actions   = ["s3:GetObject", "s3:PutObject"]
    resources = ["${aws_s3_bucket.lago.arn}/*", "${aws_s3_bucket.dashboard.arn}/*"]
  }

  statement {
    sid       = "LeerConfiguracion"
    actions   = ["ssm:GetParametersByPath", "ssm:GetParameters", "ssm:GetParameter"]
    resources = ["arn:aws:ssm:${var.region}:${local.cuenta}:parameter${local.prefijo_parametros}/*"]
  }
}

resource "aws_iam_role_policy" "airflow" {
  name   = "datos-y-configuracion"
  role   = aws_iam_role.airflow.id
  policy = data.aws_iam_policy_document.airflow.json
}

resource "aws_iam_instance_profile" "airflow" {
  name = "${var.nombre}-airflow"
  role = aws_iam_role.airflow.name
}

# --- La máquina -------------------------------------------------------------

resource "aws_instance" "airflow" {
  ami                    = data.aws_ssm_parameter.al2023.insecure_value
  instance_type          = var.tipo_instancia
  subnet_id              = aws_subnet.publica.id
  vpc_security_group_ids = [aws_security_group.airflow.id]
  iam_instance_profile   = aws_iam_instance_profile.airflow.name

  # La IP pública es solo para salir a internet; el grupo de seguridad no deja
  # entrar a nadie. Sin IP pública haría falta un NAT, que cuesta más que la máquina.
  associate_public_ip_address = true

  metadata_options {
    # IMDSv2 obligatorio. El límite de 2 saltos deja que los contenedores de
    # Docker también pidan las credenciales del rol.
    http_tokens                 = "required"
    http_put_response_hop_limit = 2
  }

  root_block_device {
    volume_type = "gp3"
    volume_size = var.disco_gb
    encrypted   = true
  }

  # Solo instala Docker, clona el repositorio y registra el servicio. El resto
  # lo hace infra/servidor/arrancar.sh, que se actualiza con el código.
  user_data = templatefile("${path.module}/plantillas/user_data.sh.tftpl", {
    repositorio = var.repositorio_github
    rama        = var.rama
    region      = var.region
    parametros  = local.prefijo_parametros
    compose_arq = var.arquitectura == "arm64" ? "aarch64" : "x86_64"
  })

  lifecycle {
    # Un AMI nuevo o un cambio en el script de arranque no deben destruir la
    # máquina y su disco. Para aplicarlos a propósito: terraform apply -replace.
    ignore_changes = [ami, user_data]
  }

  tags = { Name = "${var.nombre}-airflow" }
}

# --- Configuración que lee la máquina --------------------------------------
# Lo que no es secreto lo escribe Terraform. Los tokens se cargan a mano con
# la línea de comandos (ver docs/DESPLIEGUE.md) para que no queden en el estado.

locals {
  parametros_env = {
    AWS_DEFAULT_REGION           = var.region
    DATOS_MX_S3_BUCKET           = aws_s3_bucket.lago.bucket
    DATOS_MX_S3_DASHBOARD_BUCKET = aws_s3_bucket.dashboard.bucket
  }
}

resource "aws_ssm_parameter" "env" {
  for_each = local.parametros_env

  name  = "${local.prefijo_parametros}/env/${each.key}"
  type  = "String"
  value = each.value
}
