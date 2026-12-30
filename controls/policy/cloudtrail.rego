package pulli.cloudtrail

import data.pulli.stack

trails := stack.of("aws_cloudtrail")

everywhere(trail) if {
	trail.values.is_multi_region_trail == true
	object.get(trail.values, "enable_logging", true) == true
}

basic(trail) := stack.parts(trail, "event_selector")

advanced(trail) := [fields |
	some selector in stack.parts(trail, "advanced_event_selector")
	fields := {name: [part | some part in stack.many(selector.field_selector); part.field == name] |
		some one in stack.many(selector.field_selector)
		name := one.field
	}
]

only(fields, name, value) if {
	some part in fields[name]
	every part in fields[name] {
		part.equals == [value]
	}
}

sides := {"WriteOnly": "false", "ReadOnly": "true"}

manages(trail, _) if {
	count(basic(trail)) == 0
	count(advanced(trail)) == 0
}

manages(trail, side) if {
	some selector in basic(trail)
	object.get(selector, "include_management_events", true) != false
	object.get(selector, "read_write_type", "All") in {"All", null, side}
}

manages(trail, side) if {
	some fields in advanced(trail)
	only(fields, "eventCategory", "Management")
	object.keys(fields) - {"eventCategory", "readOnly"} == set()
	covers(fields, side)
}

covers(fields, _) if not fields.readOnly

covers(fields, side) if only(fields, "readOnly", sides[side])

records_objects(trail, side) if {
	some selector in basic(trail)
	object.get(selector, "read_write_type", "All") in {"All", null, side}
	some data_resource in stack.many(selector.data_resource)
	data_resource.type == "AWS::S3::Object"
	some value in data_resource.values
	value in {"arn:aws:s3", "arn:aws:s3:::"}
}

records_objects(trail, side) if {
	some fields in advanced(trail)
	only(fields, "eventCategory", "Data")
	only(fields, "resources.type", "AWS::S3::Object")
	object.keys(fields) - {"eventCategory", "resources.type", "readOnly"} == set()
	covers(fields, side)
}
