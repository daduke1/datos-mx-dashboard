# Red mínima: una VPC con una sola subred pública.
#
# La máquina necesita salir a internet (APIs de Banxico e INEGI, GitHub,
# BigQuery), pero nadie necesita entrar: el dashboard se sirve desde S3 y
# CloudFront, y a la máquina se llega con Session Manager. Por eso el grupo de
# seguridad no abre ningún puerto de entrada, ni siquiera el 22.

resource "aws_vpc" "principal" {
  cidr_block           = "10.0.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = true

  tags = { Name = var.nombre }
}

resource "aws_internet_gateway" "principal" {
  vpc_id = aws_vpc.principal.id

  tags = { Name = var.nombre }
}

data "aws_availability_zones" "disponibles" {
  state = "available"
}

resource "aws_subnet" "publica" {
  vpc_id                  = aws_vpc.principal.id
  cidr_block              = "10.0.1.0/24"
  availability_zone       = data.aws_availability_zones.disponibles.names[0]
  map_public_ip_on_launch = true

  tags = { Name = "${var.nombre}-publica" }
}

resource "aws_route_table" "publica" {
  vpc_id = aws_vpc.principal.id

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.principal.id
  }

  tags = { Name = "${var.nombre}-publica" }
}

resource "aws_route_table_association" "publica" {
  subnet_id      = aws_subnet.publica.id
  route_table_id = aws_route_table.publica.id
}

resource "aws_security_group" "airflow" {
  name        = "${var.nombre}-airflow"
  description = "Maquina de Airflow: solo trafico de salida"
  vpc_id      = aws_vpc.principal.id

  tags = { Name = "${var.nombre}-airflow" }
}

resource "aws_vpc_security_group_egress_rule" "salida" {
  security_group_id = aws_security_group.airflow.id
  description       = "Salida a internet"
  ip_protocol       = "-1"
  cidr_ipv4         = "0.0.0.0/0"
}
