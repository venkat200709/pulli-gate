package pulli.verdict

import data.pulli.rules

where(name, item) := object.get(object.get(rules[name], "where", {}), item.address, {item.address})

finding(name, item, place, message) := {
	"msg": sprintf("%s %s", [item.address, message]),
	"details": object.union(
		{"check": sprintf("pulli.%s", [name]), "resource": item.address},
		{key: value | some key, value in {"where": place}; place != item.address},
	),
}

deny contains finding(name, item, place, rules[name].otherwise) if {
	some name
	some item in rules[name].applies
	not item.address in rules[name].holds
	some place in where(name, item)
}

warn contains finding(name, item, item.address, "holds") if {
	some name
	some item in rules[name].applies
	item.address in rules[name].holds
}
