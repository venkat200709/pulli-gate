package pulli.rules.iam_no_cloudshell

import data.pulli.iam

applies := iam.holders

otherwise := "may use AWS CloudShell without limits"

where[holder.address] contains address if {
	some holder in applies
	some address in iam.managed(holder, "AWSCloudShellFullAccess")
}

holds contains holder.address if {
	some holder in applies
	not where[holder.address]
}
