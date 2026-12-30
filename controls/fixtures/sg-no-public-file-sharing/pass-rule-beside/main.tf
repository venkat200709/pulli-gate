resource "aws_security_group" "web" {
  name_prefix = "web-"
  description = "Web server"
}

resource "aws_security_group_rule" "files" {
  type              = "ingress"
  security_group_id = aws_security_group.web.id
  protocol          = "tcp"
  from_port         = 445
  to_port           = 445
  cidr_blocks       = ["10.20.0.0/16"]
}

resource "aws_vpc_security_group_ingress_rule" "files" {
  security_group_id = aws_security_group.web.id
  ip_protocol       = "tcp"
  from_port         = 445
  to_port           = 445
  cidr_ipv4         = "10.20.0.0/16"
}
