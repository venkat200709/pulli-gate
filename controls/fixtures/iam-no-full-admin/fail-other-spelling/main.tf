resource "aws_iam_policy" "everything" {
  name_prefix = "everything-"
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = {
      Effect   = "Allow"
      Action   = ["logs:PutLogEvents", "*:*"]
      Resource = ["arn:aws:*:*:*:*"]
    }
  })
}
