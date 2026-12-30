package pulli.rules.kms_rotation

import data.pulli.stack

applies := stack.of("aws_kms_key")

otherwise := "does not rotate its key material"

holds contains key.address if {
	some key in applies
	key.values.enable_key_rotation == true
}

holds contains key.address if {
	some key in applies
	spec := key.values.customer_master_key_spec
	not spec in {null, "", "SYMMETRIC_DEFAULT"}
}
