package pulli.network

import data.pulli.stack

admin := {22, 3389}

file_sharing := {445}

everyone_v4(range) if {
	contains(range, ".")
	to_number(split(range, "/")[1]) < 8
}

everyone_v6(range) if {
	contains(range, ":")
	to_number(split(range, "/")[1]) < 16
	not net.cidr_contains("fc00::/7", range)
}

carries(rule, protocol) if lower(sprintf("%v", [rule.protocol])) in {"-1", "all"}

carries(rule, "tcp") if lower(sprintf("%v", [rule.protocol])) in {"tcp", "6"}

carries(rule, "udp") if lower(sprintf("%v", [rule.protocol])) in {"udp", "17"}

all_ports(rule) if lower(sprintf("%v", [rule.protocol])) in {"-1", "all"}

all_ports(rule) if {
	object.get(rule, "from_port", null) == null
	object.get(rule, "to_port", null) == null
}

reaches(rule, port) if all_ports(rule)

reaches(rule, port) if {
	rule.from_port <= port
	port <= rule.to_port
}

listed(ids) := {entry.cidr |
	some prefixes in stack.of("aws_ec2_managed_prefix_list")
	prefixes.values.id in ids
	some entry in stack.parts(prefixes, "entry")
} | {entry.values.cidr |
	some prefixes in stack.of("aws_ec2_managed_prefix_list")
	prefixes.values.id in ids
	some entry in stack.beside("aws_ec2_managed_prefix_list_entry", "prefix_list_id", prefixes)
}

ranges(rule, keys) := {range | some key in keys; some range in stack.many(object.get(rule, key, null))} | listed({id | some key in {"prefix_list_ids", "prefix_list_id"}; some id in stack.many(object.get(rule, key, null))})

inward(group) := ({{"where": group.address, "rule": rule} | some rule in stack.parts(group, "ingress")} | {{"where": item.address, "rule": item.values} |
	some item in stack.beside("aws_security_group_rule", "security_group_id", group)
	item.values.type == "ingress"
}) | {{"where": item.address, "rule": item.values} |
	some item in stack.beside("aws_vpc_security_group_ingress_rule", "security_group_id", group)
}

reachable(group, ports) := {{"where": one.where, "range": range} |
	some one in inward(group)
	some protocol in {"tcp", "udp"}
	carries(renamed(one.rule), protocol)
	some port in ports
	reaches(renamed(one.rule), port)
	some range in ranges(one.rule, {"cidr_blocks", "ipv6_cidr_blocks", "cidr_ipv4", "cidr_ipv6"})
}

renamed(rule) := object.union(rule, {"protocol": rule.ip_protocol}) if rule.ip_protocol

renamed(rule) := rule if not rule.ip_protocol

steps(acl) := {object.union(rule, {"where": acl.address, "number": rule.rule_no}) | some rule in stack.parts(acl, "ingress")} | {object.union(item.values, {"where": item.address, "number": item.values.rule_number, "action": item.values.rule_action}) |
	some item in stack.beside("aws_network_acl_rule", "network_acl_id", acl)
	not item.values.egress == true
}

lets_in(steps_of_acl) := {step.where |
	some step in steps_of_acl
	lower(step.action) == "allow"
	some family in ["cidr_block", "ipv6_cidr_block"]
	wide(family, step[family])
	some protocol in {"tcp", "udp"}
	carries(step, protocol)
	some port in admin
	reaches(step, port)
	not stopped(steps_of_acl, step, family, protocol, port)
}

wide("cidr_block", range) if everyone_v4(range)

wide("ipv6_cidr_block", range) if everyone_v6(range)

stopped(steps_of_acl, allowed, family, protocol, port) if {
	some step in steps_of_acl
	lower(step.action) == "deny"
	step.number < allowed.number
	step[family] in {"0.0.0.0/0", "::/0"}
	carries(step, protocol)
	reaches(step, port)
}
