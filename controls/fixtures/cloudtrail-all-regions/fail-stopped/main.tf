resource "aws_cloudtrail" "audit" {
  name                  = "audit"
  s3_bucket_name        = aws_s3_bucket.audit.id
  is_multi_region_trail = true
  enable_logging        = false
}

resource "aws_s3_bucket" "audit" {
  bucket_prefix = "audit-"
}
