resource "aws_security_group" "web" {
  name_prefix = "web-"
  description = "Web server"

  ingress {
    from_port   = 445
    to_port     = 445
    protocol    = "tcp"
    cidr_blocks = ["10.20.0.0/16"]
  }
}
