resource "aws_security_group" "web" {
  name_prefix = "web-"
  description = "Web server"

  ingress {
    from_port        = 137
    to_port          = 445
    protocol         = "tcp"
    ipv6_cidr_blocks = ["::/0"]
  }
}
