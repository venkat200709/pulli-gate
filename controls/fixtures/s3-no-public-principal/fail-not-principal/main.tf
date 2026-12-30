resource "aws_s3_bucket" "logs" {
  bucket_prefix = "app-logs-"
}

resource "aws_s3_bucket_policy" "logs" {
  bucket = aws_s3_bucket.logs.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid          = "AnyoneButOneRole"
      Effect       = "Allow"
      NotPrincipal = { AWS = "arn:aws:iam::111122223333:role/blocked" }
      Action       = "s3:GetObject"
      Resource     = "${aws_s3_bucket.logs.arn}/*"
    }]
  })
}
