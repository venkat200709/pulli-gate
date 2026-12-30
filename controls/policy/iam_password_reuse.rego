package pulli.rules.iam_password_reuse

import data.pulli.stack

applies := stack.of("aws_iam_account_password_policy")

otherwise := "lets people use one of their last 24 passwords again"

holds contains rules.address if {
	some rules in applies
	rules.values.password_reuse_prevention >= 24
}
