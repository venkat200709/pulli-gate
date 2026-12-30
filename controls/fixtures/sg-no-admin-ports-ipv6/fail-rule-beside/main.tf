resource "aws_security_group" "web" {
  name_prefix = "web-"
  description = "Web server"
}

resource "aws_vpc_security_group_ingress_rule" "desktop" {
  security_group_id = aws_security_group.web.id
  ip_protocol       = "tcp"
  from_port         = 3389
  to_port           = 3389
  cidr_ipv6         = "2000::/3"
}
