package pulli.policy

import data.pulli.stack

limits := {
	"aws:principalaccount",
	"aws:principalarn",
	"aws:principalorgid",
	"aws:principalorgpaths",
	"aws:sourceaccount",
	"aws:sourcearn",
	"aws:sourcevpc",
	"aws:sourcevpce",
	"kms:calleraccount",
}

operators := {"StringEquals", "StringLike", "ArnEquals", "ArnLike"}

inside(item) := {item.address: stack.text(item, "policy")}

inside(item) := {} if not stack.text(item, "policy")

texts(item, kind, path) := object.union(inside(item), {other.address: object.get(other.values, "policy", "not readable") |
	some other in stack.beside(kind, path, item)
})

statements(text) := {statement | some statement in stack.many(json.unmarshal(text).Statement)}

everyone("*")

everyone(principal) if "*" in stack.many(principal.AWS)

limited(statement) if {
	some operator, tests in statement.Condition
	operator in operators
	some key, value in tests
	lower(key) in limits
	every item in stack.many(value) {
		narrow(item)
	}
}

limited(statement) if {
	some key, value in statement.Condition.IpAddress
	lower(key) == "aws:sourceip"
	every range in stack.many(value) {
		some_addresses(range)
	}
}

some_addresses(range) if {
	regex.match(`^[0-9.]+(/[0-9]+)?$`, range)
	to_number(split(concat("", [range, "/32"]), "/")[1]) >= 8
}

some_addresses(range) if {
	regex.match(`^[0-9a-fA-F:]*:[0-9a-fA-F:]*(/[0-9]+)?$`, range)
	to_number(split(concat("", [range, "/128"]), "/")[1]) >= 32
}

narrow(value) if not regex.match(`[*?]|\$\{`, value)

narrow(value) if regex.match(`^arn:[^:*]+:[^:*]+:[^:]*:[0-9]{12}:`, value)

narrow(value) if regex.match(`^(o-[a-z0-9]{10,32}|vpce?-[0-9a-f]+)`, value)

lets_anyone_in(text) if not json.is_valid(text)

lets_anyone_in(text) if {
	some statement in statements(text)
	statement.Effect == "Allow"
	everyone(statement.Principal)
	not limited(statement)
}

lets_anyone_in(text) if {
	some statement in statements(text)
	statement.Effect == "Allow"
	statement.NotPrincipal
}

all_actions(statement) if {
	some action in stack.many(statement.Action)
	action in {"*", "*:*"}
}

all_actions(statement) if {
	statement.NotAction
	not "iam:*" in {lower(action) | some action in stack.many(statement.NotAction)}
}

all_resources(statement) if {
	some resource in stack.many(statement.Resource)
	regex.match(`^(\*+|arn:[^:]*(:\*)+)$`, resource)
}

all_resources(statement) if statement.NotResource

full_admin(text) if not json.is_valid(text)

full_admin(text) if {
	some statement in statements(text)
	statement.Effect == "Allow"
	all_actions(statement)
	all_resources(statement)
}
