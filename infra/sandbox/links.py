import hashlib
import re

ACCOUNT = "000000000000"
VALUE = object()
OWN = ("id", "arn", "name")
ARN_IS_ID = ("aws_iam_policy", "aws_sns_topic", "aws_secretsmanager_secret", "aws_lb", "aws_lb_target_group")
HEX_ID = {"aws_launch_template": "lt", "aws_transfer_server": "s"}
OWN_NAMES = ("aws_s3_bucket", "aws_iam_", "aws_cloudwatch_log_group", "aws_cloudtrail")
ALSO = {
    "aws_s3_bucket": ("bucket",),
    "aws_kms_key": ("key_id",),
    "aws_vpc": ("default_security_group_id", "default_network_acl_id", "default_route_table_id", "main_route_table_id"),
}
ARN = {
    "aws_s3_bucket": "arn:aws:s3:::{name}",
    "aws_kms_key": "arn:aws:kms:{region}:{account}:key/{name}",
    "aws_kms_alias": "arn:aws:kms:{region}:{account}:{name}",
    "aws_iam_role": "arn:aws:iam::{account}:role/{name}",
    "aws_iam_policy": "arn:aws:iam::{account}:policy/{name}",
    "aws_iam_user": "arn:aws:iam::{account}:user/{name}",
    "aws_iam_group": "arn:aws:iam::{account}:group/{name}",
    "aws_iam_instance_profile": "arn:aws:iam::{account}:instance-profile/{name}",
    "aws_cloudwatch_log_group": "arn:aws:logs:{region}:{account}:log-group:{name}",
    "aws_cloudtrail": "arn:aws:cloudtrail:{region}:{account}:trail/{name}",
}


def resources(module):
    yield from module.get("resources", [])
    for child in module.get("child_modules", []):
        yield from resources(child)


def without_index(address):
    return re.sub(r"\[(?:\"[^\"]*\"|[^\]]*)\]", "", address)


def made_up(address):
    plain = address.replace(".", "-")
    if re.fullmatch(r"[\w-]{1,48}", plain):
        return f"{plain}-offline"
    short = re.sub(r"[^\w-]", "", plain)[:40]
    return f"{short}-{hashlib.sha256(address.encode()).hexdigest()[:8]}-offline"


def drawn(kind, address, planned):
    seed = hashlib.sha256(address.encode()).hexdigest()
    if kind == "random_shuffle":
        return {"result": (planned.get("input") or [])[: planned.get("result_count")]}
    if kind == "random_integer":
        return {"result": planned.get("min")}
    return {key: f"r{seed[:7]}" for key in ("id", "result", "hex", "b64_url", "b64_std")} | {"dec": str(int(seed[:7], 16))}


def stand_in(item, region):
    kind, planned, unknown = item["type"], item["change"]["after"] or {}, item["change"]["after_unknown"]
    if kind.startswith("random_"):
        found = drawn(kind, item["address"], planned)
        return {key: value for key, value in found.items() if unknown.get(key) and value not in (None, [])}
    invented = made_up(item["address"])
    called = planned.get("bucket") if kind == "aws_s3_bucket" else planned.get("name")
    name = called if called and kind.startswith(OWN_NAMES) else invented
    service = kind.split("_")[1]
    pattern = ARN.get(kind, "arn:aws:" + service + ":{region}:{account}:{name}")
    values = {key: name for key in (*OWN, "bucket", "key_id") if unknown.get(key) is True}
    if "arn" in values:
        values["arn"] = pattern.format(name=name, region=region, account=ACCOUNT)
        if kind in ARN_IS_ID:
            values["id"] = values["arn"]
    if kind in HEX_ID and "id" in values:
        values["id"] = f"{HEX_ID[kind]}-{hashlib.sha256(item['address'].encode()).hexdigest()[:17]}"
    if unknown.get("execution_arn") is True:
        values["execution_arn"] = f"arn:aws:execute-api:{region}:{ACCOUNT}:{name}"
    values |= {
        key: f"{invented}-{key.replace('_', '-')}"
        for key in ALSO.get(kind, ())
        if unknown.get(key) is True and key not in values
    }
    return values


def stand_ins(plan, region):
    return {
        item["address"]: stand_in(item, region)
        for item in plan["resource_changes"]
        if item["mode"] == "managed" and item["change"].get("after") is not None
    }


def nothing(value):
    return value is None or value is False or value in ("", [], {})


def settled(gap):
    if isinstance(gap, dict):
        return all(settled(inner) for inner in gap.values())
    return all(settled(inner) for inner in gap) if isinstance(gap, list) else gap is not True


def agrees(planned, known, gap):
    if gap is True:
        return True
    if isinstance(planned, dict) and isinstance(known, dict):
        gaps = gap if isinstance(gap, dict) else {}
        return all(agrees(planned.get(key), known.get(key), gaps.get(key)) for key in {*planned, *gaps})
    if isinstance(planned, list) and isinstance(known, list) and not settled(gap):
        return len(planned) == len(known)
    return planned == known or (nothing(planned) and nothing(known))


def inside(written, key):
    found = []
    for part in written:
        inner = part if part is VALUE else part.get(key)
        found += inner if isinstance(inner, list) else [] if inner is None else [VALUE]
    return found


def set_by_code(known, written):
    if VALUE in written:
        return known
    if isinstance(known, list):
        return [set_by_code(item, written) for item in known]
    if isinstance(known, dict):
        return {key: set_by_code(value, inside(written, key)) for key, value in known.items()}
    return known if written else None


def filled(planned, known, gap, written):
    if not written or known is None:
        return planned
    if gap is True:
        return set_by_code(known, written)
    if isinstance(gap, dict) and isinstance(planned, dict) and isinstance(known, dict):
        return planned | {
            key: filled(planned.get(key), known.get(key), inner, inside(written, key)) for key, inner in gap.items() if inner
        }
    if isinstance(gap, list) and isinstance(planned, list) and isinstance(known, list):
        left, result = list(known), []
        for item, inner in zip(planned, gap):
            match = next((other for other in left if agrees(item, other, inner)), None)
            if match is not None:
                left.remove(match)
            result.append(filled(item, match, inner, written))
        return result
    return planned


def configured(module, prefix=""):
    for item in module.get("resources", []):
        yield {**item, "address": prefix + item["address"]}
    for name, call in module.get("module_calls", {}).items():
        yield from configured(call["module"], f"{prefix}module.{name}.")


def flat(plan):
    values, code = plan["planned_values"]["root_module"], plan["configuration"]["root_module"]
    if "child_modules" in values or "module_calls" in code:
        values["resources"] = list(resources(values))
        code["resources"] = list(configured(code))
        values.pop("child_modules", None)
        code.pop("module_calls", None)
    return plan


def fill(plan, known, given):
    blocks = configured(plan["configuration"]["root_module"])
    written = {item["address"]: item.get("expressions", {}) for item in blocks}
    complete = {}
    for item in plan["resource_changes"]:
        after = item["change"].get("after")
        if after is None or item["address"] not in known:
            continue
        expressions = [written.get(without_index(item["address"]), {})]
        values = filled(after, known[item["address"]], item["change"]["after_unknown"], expressions)
        values |= {key: value for key, value in given.get(item["address"], {}).items() if values.get(key) is None}
        complete[item["address"]] = item["change"]["after"] = values
    for item in resources(plan["planned_values"]["root_module"]):
        item["values"] = complete.get(item["address"], item.get("values", {}))
    return plan


def texts(value, path=""):
    if isinstance(value, dict):
        for key, inner in value.items():
            yield from texts(inner, f"{path}.{key}" if path else key)
    elif isinstance(value, list):
        for inner in value:
            yield from texts(inner, path)
    elif isinstance(value, str) and value:
        yield path, value


def links(plan):
    managed = [item for item in resources(plan["planned_values"]["root_module"]) if item["mode"] == "managed"]
    owners = {}
    for item in managed:
        for key in (*OWN, *ALSO.get(item["type"], ())):
            value = item["values"].get(key)
            if isinstance(value, str) and value:
                owners.setdefault(value, {}).setdefault(item["address"])
    found = {}
    for item in managed:
        for path, value in texts(item["values"]):
            others = [address for address in owners.get(value, {}) if address != item["address"]]
            if others and path not in OWN:
                known = found.setdefault(item["address"], {}).setdefault(path, [])
                known += [address for address in others if address not in known]
    return found
