resource "aws_iam_user" "analyst" {
  name = "night-analyst"
}

resource "aws_iam_policy_attachment" "analyst" {
  name       = "analyst"
  users      = ["night-analyst"]
  policy_arn = "arn:aws:iam::aws:policy/AmazonAthenaFullAccess"
}
