package pulli.rules.iam_users_through_groups

import data.pulli.iam
import data.pulli.stack

applies := stack.of("aws_iam_user")

otherwise := "gets rights directly instead of through a group"

where[user.address] contains item.address if {
	some user in applies
	some item in (iam.inline(user) | iam.attachments(user))
}

holds contains user.address if {
	some user in applies
	not where[user.address]
}
