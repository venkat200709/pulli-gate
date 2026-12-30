package pulli.iam

import data.pulli.stack

holders := stack.of_any({"aws_iam_role", "aws_iam_group", "aws_iam_user"})

names := {
	"aws_iam_role": {"one": "role", "many": "roles", "inline": "aws_iam_role_policy", "attached": "aws_iam_role_policy_attachment", "exclusive": "aws_iam_role_policy_attachments_exclusive"},
	"aws_iam_group": {"one": "group", "many": "groups", "inline": "aws_iam_group_policy", "attached": "aws_iam_group_policy_attachment", "exclusive": "aws_iam_group_policy_attachments_exclusive"},
	"aws_iam_user": {"one": "user", "many": "users", "inline": "aws_iam_user_policy", "attached": "aws_iam_user_policy_attachment", "exclusive": "aws_iam_user_policy_attachments_exclusive"},
}

inline(holder) := stack.beside(names[holder.type].inline, names[holder.type].one, holder)

attachments(holder) := stack.beside(names[holder.type].attached, names[holder.type].one, holder) | stack.beside("aws_iam_policy_attachment", names[holder.type].many, holder)

attached(holder) := ({{"where": item.address, "arn": object.get(item.values, "policy_arn", "")} | some item in attachments(holder)} | {{"where": item.address, "arn": arn} |
	some item in stack.beside(names[holder.type].exclusive, sprintf("%s_name", [names[holder.type].one]), holder)
	some arn in stack.parts(item, "policy_arns")
}) | {{"where": holder.address, "arn": arn} | some arn in stack.parts(holder, "managed_policy_arns")}

texts(holder) := ({{"where": item.address, "text": object.get(item.values, "policy", "not readable")} | some item in inline(holder)} | {{"where": holder.address, "text": part.policy} | some part in stack.parts(holder, "inline_policy"); part.policy}) | {{"where": policy.address, "text": object.get(policy.values, "policy", "not readable")} |
	some one in attached(holder)
	some policy in stack.of("aws_iam_policy")
	policy.values.arn == one.arn
}

managed(holder, name) := {one.where |
	some one in attached(holder)
	regex.match(sprintf("^arn:[^:]*:iam::aws:policy/(.*/)?%s$", [name]), one.arn)
}
