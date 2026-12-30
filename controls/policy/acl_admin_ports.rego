package pulli.rules.acl_admin_ports

import data.pulli.network
import data.pulli.stack

networks := stack.of("aws_vpc")

applies := networks | stack.of("aws_network_acl")

otherwise := "has a network ACL that lets the internet reach SSH or remote desktop"

defaults(vpc) := stack.beside("aws_default_network_acl", "default_network_acl_id", vpc)

opened(vpc) := network.lets_in(union({network.steps(acl) | some acl in defaults(vpc)}) | network.steps(vpc))

where[item.address] contains address if {
	some item in stack.of("aws_network_acl")
	some address in network.lets_in(network.steps(item))
}

where[vpc.address] contains address if {
	some vpc in networks
	some address in opened(vpc)
}

holds contains item.address if {
	some item in stack.of("aws_network_acl")
	not where[item.address]
}

holds contains vpc.address if {
	some vpc in networks
	count(defaults(vpc)) == 1
	not where[vpc.address]
}
