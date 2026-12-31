resource "aws_instance" "web" {
  ami                  = "ami-00000000000000000"
  instance_type        = "t3.micro"
  iam_instance_profile = aws_iam_instance_profile.web.name
}

resource "aws_iam_instance_profile" "web" {
  name_prefix = "web-"
}
