package pulli.rules.iam_no_full_admin

import data.pulli.iam
import data.pulli.policy
import data.pulli.stack

applies := iam.holders | stack.of("aws_iam_policy")

otherwise := "allows every action on everything"

where[holder.address] contains address if {
	some holder in iam.holders
	some address in iam.managed(holder, "AdministratorAccess")
}

where[holder.address] contains one.where if {
	some holder in iam.holders
	some one in iam.texts(holder)
	policy.full_admin(one.text)
}

where[item.address] contains item.address if {
	some item in stack.of("aws_iam_policy")
	policy.full_admin(object.get(item.values, "policy", "not readable"))
}

holds contains item.address if {
	some item in applies
	not where[item.address]
}
