resource "aws_iam_user" "analyst" {
  name = "attached-analyst"
}

resource "aws_iam_user_policy_attachment" "analyst" {
  user       = aws_iam_user.analyst.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonAthenaFullAccess"
}
