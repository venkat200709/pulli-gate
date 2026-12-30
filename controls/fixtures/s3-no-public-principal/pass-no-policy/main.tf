resource "aws_s3_bucket" "logs" {
  bucket_prefix = "app-logs-"
}
