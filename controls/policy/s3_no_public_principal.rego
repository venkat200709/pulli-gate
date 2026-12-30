package pulli.rules.s3_no_public_principal

import data.pulli.policy
import data.pulli.s3

applies := s3.buckets

otherwise := "has a policy that lets anyone in"

where[bucket.address] contains address if {
	some bucket in applies
	some address, text in s3.policies(bucket)
	policy.lets_anyone_in(text)
}

holds contains bucket.address if {
	some bucket in applies
	every text in s3.policies(bucket) {
		not policy.lets_anyone_in(text)
	}
}
