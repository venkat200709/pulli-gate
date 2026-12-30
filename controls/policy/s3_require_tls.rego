package pulli.rules.s3_require_tls

import data.pulli.policy
import data.pulli.s3
import data.pulli.stack

applies := s3.buckets

otherwise := "accepts requests over plain HTTP"

holds contains bucket.address if {
	some bucket in applies
	every text in s3.policies(bucket) {
		json.is_valid(text)
	}
	count({json.unmarshal(text) | some text in s3.policies(bucket)}) == 1
	some text in s3.policies(bucket)
	some statement in policy.statements(text)
	statement.Effect == "Deny"
	policy.everyone(statement.Principal)
	some action in stack.many(statement.Action)
	action in {"s3:*", "*"}
	covers(bucket.values.arn, stack.many(statement.Resource))
	object.keys(statement.Condition) == {"Bool"}
	object.keys(statement.Condition.Bool) == {"aws:SecureTransport"}
	{lower(sprintf("%v", [value])) | some value in stack.many(statement.Condition.Bool["aws:SecureTransport"])} == {"false"}
}

covers(arn, named) if "*" in named

covers(arn, named) if {
	arn in named
	sprintf("%s/*", [arn]) in named
}
