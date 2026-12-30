import json
import re
from collections.abc import Iterable, Iterator
from fnmatch import fnmatchcase
from typing import Any

from pulli.plan import Plan, Resource, attached, linked, managed, values_of

Statement = dict[str, Any]
OFFLINE_ACCOUNT = "000000000000"
COGNITO = "cognito-identity.amazonaws.com"
JUDGED_BY_CONTROLS = {"aws_s3_bucket", "aws_s3_bucket_policy", "aws_kms_key", "aws_kms_key_policy"}
ATTACHMENTS = (
    "aws_iam_role_policy_attachment.role",
    "aws_iam_group_policy_attachment.group",
    "aws_iam_policy_attachment.roles",
    "aws_iam_policy_attachment.groups",
)
INLINE = ("aws_iam_role_policy.role", "aws_iam_group_policy.group")
MANAGED = "arn:aws:iam::aws:policy/"
EVERY_FILE = {"AdministratorAccess", "PowerUserAccess", "AmazonS3FullAccess"}
MANAGED_RIGHTS = {"s3:GetObject": EVERY_FILE | {"AmazonS3ReadOnlyAccess", "ReadOnlyAccess"}, "s3:PutObject": EVERY_FILE}


def _many(value: Any) -> list[Any]:
    return value if isinstance(value, list) else [] if value is None else [value]


def statements(text: Any) -> list[Statement]:
    try:
        policy = json.loads(text)
    except (TypeError, ValueError):
        return []
    return (
        [item for item in _many(policy.get("Statement")) if isinstance(item, dict)] if isinstance(policy, dict) else []
    )


def written_for(plan: Plan, item: Resource, beside: str) -> list[Statement]:
    others = [other["values"].get("policy") for other in attached(plan, beside, item["address"])]
    return [statement for text in (item["values"].get("policy"), *others) for statement in statements(text)]


def _names(statement: Statement, who: str) -> bool:
    principal = statement.get("Principal")
    if not isinstance(principal, dict):
        return False
    given = _many(principal.get("AWS" if who.isdigit() else "Service"))
    return any(who == name or who in str(name).split(":") for name in given)


def lets(given: Iterable[Statement], who: str, action: str) -> bool:
    about = [item for item in given if names_action(item, action)]
    allowed = any(item.get("Effect") == "Allow" and _names(item, who) for item in about)
    return allowed and not any(
        item.get("Effect") == "Deny"
        and not item.get("Condition")
        and (item.get("Principal") == "*" or _names(item, who))
        for item in about
    )


def names_action(statement: Statement, action: str) -> bool:
    return any(fnmatchcase(action.lower(), str(name).lower()) for name in _many(statement.get("Action")))


def texts_in(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict | list):
        for inner in value.values() if isinstance(value, dict) else value:
            yield from texts_in(inner)


def _signed_in_elsewhere(statement: Statement) -> Iterator[str]:
    principal, conditions = statement.get("Principal"), statement.get("Condition")
    given = [item for item in (conditions.values() if isinstance(conditions, dict) else ()) if isinstance(item, dict)]
    narrowed = {
        key
        for tests in given
        for key, value in tests.items()
        if value and not any(str(item).startswith("*") for item in _many(value))
    }
    for name in map(str, _many(principal.get("Federated") if isinstance(principal, dict) else None)):
        site = name.split("oidc-provider/")[-1]
        needed = f"{site}:aud" if site == COGNITO else f"{site}:sub"
        if ":saml-provider/" not in name and needed not in narrowed:
            yield f"everyone who signs in at {site}"


def _strangers(statement: Statement, known: set[str]) -> Iterator[str]:
    principal = statement.get("Principal")
    named = _many(principal.get("AWS")) if isinstance(principal, dict) else _many(principal)
    if "*" in named or "NotPrincipal" in statement:
        yield "everyone on AWS"
    yield from _signed_in_elsewhere(statement)
    given = " ".join(map(str, named)) + (json.dumps(statement.get("Condition")) if "*" in named else "")
    for account in dict.fromkeys(re.findall(r"(?<!\d)\d{12}(?!\d)", given)):
        if account not in known:
            yield f"AWS account {account}"


def strangers(plan: Plan, known: Iterable[str]) -> list[tuple[str, str]]:
    ours = {OFFLINE_ACCOUNT, *known}
    found = [
        (item["address"], who)
        for item in managed(plan)
        for text in texts_in(item["values"])
        for statement in statements(text)
        if statement.get("Effect") == "Allow"
        for who in _strangers(statement, ours)
        if who != "everyone on AWS" or item["type"] not in JUDGED_BY_CONTROLS
    ]
    return list(dict.fromkeys(found))


def granted_to(plan: Plan, address: str) -> Iterator[Statement]:
    for inline in values_of(plan, address).get("inline_policy") or []:
        yield from statements(inline.get("policy"))
    for place in INLINE:
        for item in attached(plan, place, address):
            yield from statements(item["values"].get("policy"))
    policies = {item["address"]: item for item in managed(plan) if item["type"] == "aws_iam_policy"}
    for place in ATTACHMENTS:
        for item in attached(plan, place, address):
            for name in linked(plan, item["address"], "policy_arn"):
                if name in policies:
                    yield from statements(policies[name]["values"].get("policy"))


def _bucket_arns(plan: Plan, address: str) -> list[str]:
    allowed = [item for item in granted_to(plan, address) if item.get("Effect") == "Allow"]
    given = [text for item in allowed for text in map(str, _many(item.get("Resource")))]
    return [found[0] for text in given if (found := re.match(r"arn:[^:]*:s3:::[^/]*", text))]


def buckets_used(plan: Plan, address: str) -> tuple[str, ...]:
    used = set(_bucket_arns(plan, address))
    buckets = [item for item in managed(plan) if item["type"] == "aws_s3_bucket"]
    return tuple(item["address"] for item in buckets if item["values"].get("arn") in used)


def buckets_elsewhere(plan: Plan, address: str) -> tuple[str, ...]:
    ours = {item["values"].get("arn") for item in managed(plan) if item["type"] == "aws_s3_bucket"}
    return tuple(dict.fromkeys(arn.split(":::")[1] for arn in _bucket_arns(plan, address) if arn not in ours))


def opens(plan: Plan, address: str, key: str, action: str = "kms:Decrypt") -> bool:
    arn = str(values_of(plan, key).get("arn"))
    return any(
        item.get("Effect") == "Allow"
        and names_action(item, action)
        and any(fnmatchcase(arn, str(text)) for text in _many(item.get("Resource")))
        for item in granted_to(plan, address)
    )


def roles_of(plan: Plan, server: str) -> list[str]:
    profiles = linked(plan, server, "iam_instance_profile")
    return [role for profile in profiles for role in linked(plan, profile, "role") if role.startswith("aws_iam_role.")]


def may(plan: Plan, address: str, action: str, target: str) -> bool:
    about = [item for item in granted_to(plan, address) if names_action(item, action)]
    named = [item for item in about if any(fnmatchcase(target, str(text)) for text in _many(item.get("Resource")))]
    allowed = any(item.get("Effect") == "Allow" and not item.get("Condition") for item in named)
    return allowed and not any(item.get("Effect") == "Deny" for item in named)


def managed_by_aws(plan: Plan, address: str) -> set[str]:
    arns = [str(item["values"].get("policy_arn")) for place in ATTACHMENTS for item in attached(plan, place, address)]
    arns += map(str, values_of(plan, address).get("managed_policy_arns") or [])
    return {arn.removeprefix(MANAGED) for arn in arns if arn.startswith(MANAGED)}


def touches(statement: Statement, action: str, target: str) -> bool:
    def listed(name: str, wanted: str) -> bool:
        return any(fnmatchcase(wanted.lower(), str(text).lower()) for text in _many(statement.get(name)))

    acts = not listed("NotAction", action) if "NotAction" in statement else listed("Action", action)
    return acts and (not listed("NotResource", target) if "NotResource" in statement else listed("Resource", target))


def might(plan: Plan, address: str, action: str, bucket: str) -> bool:
    if managed_by_aws(plan, address) & MANAGED_RIGHTS.get(action, set()):
        return True
    values, item = values_of(plan, address), next(item for item in managed(plan) if item["address"] == bucket)
    ours = [
        statement
        for statement in written_for(plan, item, "aws_s3_bucket_policy.bucket")
        if statement.get("Effect") == "Allow" and values.get("arn") and _names_role(statement, str(values["arn"]))
    ]
    target = f"{item['values'].get('arn')}/any-file"
    about = [found for found in (*granted_to(plan, address), *ours) if touches(found, action, target)]
    shut = any(found.get("Effect") == "Deny" and not found.get("Condition") for found in about)
    return any(found.get("Effect") == "Allow" for found in about) and not shut


def _names_role(statement: Statement, arn: str) -> bool:
    principal = statement.get("Principal")
    return isinstance(principal, dict) and arn in map(str, _many(principal.get("AWS")))


def grants_something(plan: Plan, address: str) -> bool:
    return bool(managed_by_aws(plan, address)) or any(
        item.get("Effect") == "Allow" for item in granted_to(plan, address)
    )
