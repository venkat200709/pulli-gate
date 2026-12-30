resource "aws_security_group" "web" {
  name_prefix = "web-"
  description = "Web server"

  ingress {
    from_port        = 22
    to_port          = 22
    protocol         = "tcp"
    ipv6_cidr_blocks = ["::/0"]
  }
}
