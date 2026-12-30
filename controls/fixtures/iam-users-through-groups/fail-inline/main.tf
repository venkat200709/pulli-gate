resource "aws_iam_user" "analyst" {
  name = "inline-analyst"
}

resource "aws_iam_user_policy" "analyst" {
  user = aws_iam_user.analyst.name
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = "athena:StartQueryExecution"
      Resource = "*"
    }]
  })
}
