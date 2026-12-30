package pulli.stack

resources := input.planned_values.root_module.resources

of(kind) := {item | some item in resources; item.type == kind; item.mode == "managed"}

of_any(kinds) := {item | some item in resources; item.type in kinds; item.mode == "managed"}

linked(item, path) := object.get(input.links, [item.address, path], [])

beside(kind, path, target) := {item |
	some item in of(kind)
	target.address in linked(item, path)
}

many(null) := []

many(value) := value if is_array(value)

many(value) := [value] if {
	not is_array(value)
	not is_null(value)
}

parts(item, key) := many(object.get(item.values, key, null))

block_of(address) := regex.replace(address, `\[("[^"]*"|[^\]]*)\]`, "")

sets(item, key) if {
	some block in input.configuration.root_module.resources
	block.address == block_of(item.address)
	block.expressions[key]
}

text(item, key) := item.values[key] if is_string(item.values[key])

text(item, key) := "not readable" if {
	not is_string(object.get(item.values, key, null))
	sets(item, key)
}
