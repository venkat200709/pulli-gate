package pulli.rules.sg_public_file_sharing

import data.pulli.network
import data.pulli.stack

applies := stack.of("aws_security_group")

otherwise := "lets the internet reach Windows file sharing"

where[group.address] contains found.where if {
	some group in applies
	some found in network.reachable(group, network.file_sharing)
	everyone(found.range)
}

holds contains group.address if {
	some group in applies
	not where[group.address]
}

everyone(range) if network.everyone_v4(range)

everyone(range) if network.everyone_v6(range)
