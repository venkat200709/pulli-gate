resource "aws_security_group" "web" {
  name_prefix = "web-"
  description = "Web server"

  ingress {
    from_port   = 3000
    to_port     = 4000
    protocol    = "tcp"
    cidr_blocks = ["0.0.0.0/0"]
  }
}
