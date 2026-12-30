package pulli.rules.sg_admin_ports_ipv6

import data.pulli.network
import data.pulli.stack

applies := stack.of("aws_security_group")

otherwise := "lets every IPv6 address reach SSH or remote desktop"

where[group.address] contains found.where if {
	some group in applies
	some found in network.reachable(group, network.admin)
	network.everyone_v6(found.range)
}

holds contains group.address if {
	some group in applies
	not where[group.address]
}
