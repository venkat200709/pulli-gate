resource "aws_iam_user" "someone" {
  name = "someone"
}

resource "aws_iam_user_policy_attachments_exclusive" "someone" {
  user_name   = aws_iam_user.someone.name
  policy_arns = ["arn:aws:iam::aws:policy/AWSCloudShellFullAccess"]
}
