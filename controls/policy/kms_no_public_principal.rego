package pulli.rules.kms_no_public_principal

import data.pulli.policy
import data.pulli.stack

applies := stack.of("aws_kms_key")

policies(key) := policy.texts(key, "aws_kms_key_policy", "key_id")

otherwise := "has a policy that lets anyone use it"

where[key.address] contains address if {
	some key in applies
	some address, text in policies(key)
	policy.lets_anyone_in(text)
}

holds contains key.address if {
	some key in applies
	every text in policies(key) {
		not policy.lets_anyone_in(text)
	}
}
