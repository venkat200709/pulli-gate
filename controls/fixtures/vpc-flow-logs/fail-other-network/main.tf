resource "aws_vpc" "main" {
  cidr_block = "10.20.0.0/16"
}

resource "aws_vpc" "other" {
  cidr_block = "10.30.0.0/16"
}

resource "aws_s3_bucket" "flow" {
  bucket_prefix = "flow-"
}

resource "aws_flow_log" "main" {
  vpc_id               = aws_vpc.other.id
  traffic_type         = "ALL"
  log_destination_type = "s3"
  log_destination      = aws_s3_bucket.flow.arn
}
