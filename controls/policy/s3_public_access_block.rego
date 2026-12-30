package pulli.rules.s3_public_access_block

import data.pulli.s3
import data.pulli.stack

applies := s3.buckets

otherwise := "has no public access block with all four settings on"

settings := {"block_public_acls", "block_public_policy", "ignore_public_acls", "restrict_public_buckets"}

holds contains bucket.address if {
	some bucket in applies
	blocks := stack.beside("aws_s3_bucket_public_access_block", "bucket", bucket)
	count(blocks) > 0
	every block in blocks {
		every setting in settings {
			block.values[setting] == true
		}
	}
}
