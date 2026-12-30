resource "aws_cloudtrail" "audit" {
  name           = "audit"
  s3_bucket_name = aws_s3_bucket.audit.id
}

resource "aws_s3_bucket" "audit" {
  bucket_prefix = "audit-"
}

resource "aws_s3_bucket" "audit_access" {
  bucket_prefix = "audit-access-"
}

resource "aws_s3_bucket_logging" "audit" {
  bucket        = aws_s3_bucket.audit.id
  target_bucket = aws_s3_bucket.audit_access.id
  target_prefix = "audit/"
}
