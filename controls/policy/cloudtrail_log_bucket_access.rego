package pulli.rules.cloudtrail_log_bucket_access

import data.pulli.cloudtrail
import data.pulli.stack

applies := cloudtrail.trails

otherwise := "writes to a bucket that keeps no access logs, or that is outside this stack"

logged(bucket) if count(stack.beside("aws_s3_bucket_logging", "bucket", bucket)) > 0

logged(bucket) if count(stack.parts(bucket, "logging")) > 0

holds contains trail.address if {
	some trail in applies
	some bucket in stack.of("aws_s3_bucket")
	bucket.address in stack.linked(trail, "s3_bucket_name")
	logged(bucket)
}
