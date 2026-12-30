package pulli.rules.vpc_closed_default_group

import data.pulli.stack

applies := stack.of("aws_vpc")

otherwise := "has a default security group that lets traffic through"

defaults(vpc) := stack.beside("aws_default_security_group", "vpc_id", vpc)

rules_for(target) := {item.address |
	some kind in {"aws_security_group_rule", "aws_vpc_security_group_ingress_rule", "aws_vpc_security_group_egress_rule"}
	some item in stack.beside(kind, "security_group_id", target)
}

where[vpc.address] contains address if {
	some vpc in applies
	some target in (defaults(vpc) | {vpc})
	some address in rules_for(target)
}

where[vpc.address] contains group.address if {
	some vpc in applies
	some group in defaults(vpc)
	count(stack.parts(group, "ingress")) + count(stack.parts(group, "egress")) > 0
}

holds contains vpc.address if {
	some vpc in applies
	count(defaults(vpc)) == 1
	not where[vpc.address]
}
