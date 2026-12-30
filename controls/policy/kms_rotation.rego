package pulli.rules.kms_rotation

import data.pulli.stack

applies := stack.of("aws_kms_key")

otherwise := "does not rotate its key material every year"

seldom(key) if {
	is_number(key.values.rotation_period_in_days)
	key.values.rotation_period_in_days > 365
}

holds contains key.address if {
	some key in applies
	key.values.enable_key_rotation == true
	not seldom(key)
}

holds contains key.address if {
	some key in applies
	spec := key.values.customer_master_key_spec
	not spec in {null, "", "SYMMETRIC_DEFAULT"}
}
