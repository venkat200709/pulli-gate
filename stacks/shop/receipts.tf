resource "aws_s3_bucket" "receipts" {
  bucket_prefix = "shop-receipts-"
}

resource "aws_s3_bucket_lifecycle_configuration" "receipts" {
  bucket = aws_s3_bucket.receipts.id

  rule {
    id     = "keep-for-seven-years"
    status = "Enabled"

    filter {}

    expiration {
      days = 2557
    }
  }
}

resource "aws_iam_role_policy" "web_receipts" {
  name_prefix = "web-receipts-"
  role        = aws_iam_role.web.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["s3:GetObject", "s3:PutObject"]
      Resource = "${aws_s3_bucket.receipts.arn}/*"
    }]
  })
}
