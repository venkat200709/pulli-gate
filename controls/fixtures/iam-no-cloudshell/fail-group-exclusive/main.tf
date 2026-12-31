resource "aws_iam_group" "people" {
  name = "people"
}

resource "aws_iam_group_policy_attachments_exclusive" "people" {
  group_name  = aws_iam_group.people.name
  policy_arns = ["arn:aws:iam::aws:policy/AWSCloudShellFullAccess"]
}
