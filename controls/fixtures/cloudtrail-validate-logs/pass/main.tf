resource "aws_cloudtrail" "audit" {
  name                       = "audit"
  s3_bucket_name             = aws_s3_bucket.audit.id
  enable_log_file_validation = true
}

resource "aws_s3_bucket" "audit" {
  bucket_prefix = "audit-"
}
