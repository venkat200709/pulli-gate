package pulli.rules.iam_password_length

import data.pulli.stack

applies := stack.of("aws_iam_account_password_policy")

otherwise := "accepts passwords shorter than 14 characters"

holds contains rules.address if {
	some rules in applies
	rules.values.minimum_password_length >= 14
}
