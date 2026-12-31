package pulli.rules.ec2_profile_role

import data.pulli.stack

applies := stack.of("aws_instance")

otherwise := "has an instance profile without a role"

profiles(server) := {profile |
	some profile in stack.of("aws_iam_instance_profile")
	profile.address in stack.linked(server, "iam_instance_profile")
}

empty(profile) if not stack.text(profile, "role")

empty(profile) if stack.text(profile, "role") == ""

where[server.address] contains profile.address if {
	some server in applies
	some profile in profiles(server)
	empty(profile)
}

holds contains server.address if {
	some server in applies
	stack.text(server, "iam_instance_profile")
	not where[server.address]
}
