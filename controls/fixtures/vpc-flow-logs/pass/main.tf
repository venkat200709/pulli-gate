resource "aws_vpc" "main" {
  cidr_block = "10.20.0.0/16"
}

resource "aws_cloudwatch_log_group" "main" {
  name_prefix       = "network-flow-"
  retention_in_days = 90
}

resource "aws_iam_role" "main_flow" {
  name_prefix = "network-flow-"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Action    = "sts:AssumeRole"
      Principal = { Service = "vpc-flow-logs.amazonaws.com" }
    }]
  })
}

resource "aws_iam_role_policy" "main_flow" {
  role = aws_iam_role.main_flow.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["logs:CreateLogStream", "logs:PutLogEvents", "logs:DescribeLogStreams"]
      Resource = "${aws_cloudwatch_log_group.main.arn}:*"
    }]
  })
}

resource "aws_flow_log" "main" {
  vpc_id          = aws_vpc.main.id
  traffic_type    = "ALL"
  iam_role_arn    = aws_iam_role.main_flow.arn
  log_destination = aws_cloudwatch_log_group.main.arn
}
