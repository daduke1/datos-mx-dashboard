# Bucket del lago de datos: aquí vive bronze, la copia original de cada
# respuesta de las fuentes. Es lo único que no se puede reconstruir; silver y
# gold se rehacen desde aquí con dbt.

resource "aws_s3_bucket" "lago" {
  # Los nombres de bucket son únicos en todo AWS: el número de cuenta evita choques.
  bucket        = "${var.nombre}-lago-${local.cuenta}"
  force_destroy = var.permitir_borrar_datos
}

resource "aws_s3_bucket_public_access_block" "lago" {
  bucket = aws_s3_bucket.lago.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "lago" {
  bucket = aws_s3_bucket.lago.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "lago" {
  bucket = aws_s3_bucket.lago.id

  rule {
    id     = "limpiar-subidas-incompletas"
    status = "Enabled"

    filter {}

    abort_incomplete_multipart_upload {
      days_after_initiation = 7
    }
  }
}
