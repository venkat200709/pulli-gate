resource "aws_iam_group" "analysts" {
  name = "shell-users"
}

resource "aws_iam_group_policy_attachment" "analysts" {
  group      = aws_iam_group.analysts.name
  policy_arn = "arn:aws:iam::aws:policy/AWSCloudShellFullAccess"
}
