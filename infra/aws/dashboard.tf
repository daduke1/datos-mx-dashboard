# El dashboard es una página estática: un bucket privado de S3 y CloudFront
# delante. CloudFront da HTTPS y una dirección pública sin tener que comprar un
# dominio, y el bucket no queda abierto a internet: solo CloudFront puede leerlo.
#
# La página no depende de la máquina de Airflow. Si la máquina está apagada, el
# dashboard sigue en línea con los datos de la última corrida.

resource "aws_s3_bucket" "dashboard" {
  bucket        = "${var.nombre}-dashboard-${local.cuenta}"
  force_destroy = var.permitir_borrar_datos
}

resource "aws_s3_bucket_public_access_block" "dashboard" {
  bucket = aws_s3_bucket.dashboard.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_cloudfront_origin_access_control" "dashboard" {
  name                              = "${var.nombre}-dashboard"
  description                       = "CloudFront firma sus lecturas al bucket del dashboard"
  origin_access_control_origin_type = "s3"
  signing_behavior                  = "always"
  signing_protocol                  = "sigv4"
}

# Política de caché administrada por AWS. Respeta el Cache-Control que el
# pipeline pone al subir cada archivo (cinco minutos), así que no hace falta
# invalidar la caché después de cada corrida.
data "aws_cloudfront_cache_policy" "optimizada" {
  name = "Managed-CachingOptimized"
}

resource "aws_cloudfront_distribution" "dashboard" {
  enabled             = true
  comment             = "Dashboard de ${var.nombre}"
  default_root_object = "index.html"
  # Solo Norteamérica y Europa: es la clase de precio más barata.
  price_class = "PriceClass_100"

  origin {
    origin_id                = "s3-dashboard"
    domain_name              = aws_s3_bucket.dashboard.bucket_regional_domain_name
    origin_access_control_id = aws_cloudfront_origin_access_control.dashboard.id
  }

  default_cache_behavior {
    target_origin_id       = "s3-dashboard"
    viewer_protocol_policy = "redirect-to-https"
    allowed_methods        = ["GET", "HEAD"]
    cached_methods         = ["GET", "HEAD"]
    compress               = true
    cache_policy_id        = data.aws_cloudfront_cache_policy.optimizada.id
  }

  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }

  viewer_certificate {
    # Certificado de *.cloudfront.net. Con dominio propio aquí iría uno de ACM.
    cloudfront_default_certificate = true
  }
}

data "aws_iam_policy_document" "dashboard_bucket" {
  statement {
    sid       = "SoloCloudFront"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.dashboard.arn}/*"]

    principals {
      type        = "Service"
      identifiers = ["cloudfront.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "AWS:SourceArn"
      values   = [aws_cloudfront_distribution.dashboard.arn]
    }
  }
}

resource "aws_s3_bucket_policy" "dashboard" {
  bucket = aws_s3_bucket.dashboard.id
  policy = data.aws_iam_policy_document.dashboard_bucket.json

  depends_on = [aws_s3_bucket_public_access_block.dashboard]
}
