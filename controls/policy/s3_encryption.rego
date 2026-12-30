package pulli.rules.s3_encryption

import data.pulli.s3
import data.pulli.stack

applies := s3.buckets

otherwise := "does not encrypt new objects with a KMS key, or with AES256 when it receives access logs"

algorithms(bucket) := [algorithm |
	some rules in array.concat(
		[object.get(item.values, "rule", []) | some item in stack.beside("aws_s3_bucket_server_side_encryption_configuration", "bucket", bucket)],
		[object.get(inside, "rule", []) | some inside in stack.parts(bucket, "server_side_encryption_configuration")],
	)
	some rule in stack.many(rules)
	some standard in stack.many(rule.apply_server_side_encryption_by_default)
	algorithm := standard.sse_algorithm
]

holds contains bucket.address if {
	some bucket in applies
	not s3.keeps_access_logs(bucket)
	count(algorithms(bucket)) > 0
	every algorithm in algorithms(bucket) {
		algorithm in {"aws:kms", "aws:kms:dsse"}
	}
}

holds contains bucket.address if {
	some bucket in applies
	s3.keeps_access_logs(bucket)
	count(algorithms(bucket)) > 0
	every algorithm in algorithms(bucket) {
		algorithm == "AES256"
	}
}
