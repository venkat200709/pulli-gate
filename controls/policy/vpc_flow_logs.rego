package pulli.rules.vpc_flow_logs

import data.pulli.stack

applies := stack.of("aws_vpc")

otherwise := "keeps no record of refused traffic"

holds contains vpc.address if {
	some vpc in applies
	some log in stack.beside("aws_flow_log", "vpc_id", vpc)
	upper(log.values.traffic_type) in {"ALL", "REJECT"}
}
