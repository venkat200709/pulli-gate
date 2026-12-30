import re
from collections.abc import Iterator
from typing import Any

import hcl2
from lark.exceptions import LarkError

from pulli import hcl
from pulli.masking import MASK, NAMED, SECRET_DEFAULT, SECRETS
from pulli.modules import apart, folders, is_local, line_in, source_of
from pulli.shapes import Frozen

ALLOWED_BLOCKS = {"resource", "data", "locals", "variable", "output", "terraform", "provider"}
ALLOWED_PREFIXES = ("aws_", "random_")
ALLOWED_PROVIDERS = {"aws", "random"}
MAX_BYTES = 200_000
SUPPRESSION = re.compile(r"(checkov|bridgecrew|cortex)\s*:\s*skip|(tfsec|trivy|kics)[\s:-]+ignore", re.IGNORECASE)
READS_FILES = re.compile(
    r"(?<![\w.])(file|filebase64|fileset|filemd5|filesha1|filesha256|filesha512|filebase64sha256|filebase64sha512"
    r"|templatefile)\s*\("
)
HIDES_RESOURCES = {
    "aws_cloudformation_stack",
    "aws_cloudformation_stack_set",
    "aws_cloudcontrolapi_resource",
    "aws_serverlessapplicationrepository_cloudformation_stack",
}
RUNS_CODE = {"aws_lambda_invocation"}
KEEPS_SECRETS = {"aws_iam_access_key", "aws_iam_user_login_profile", "aws_iam_service_specific_credential"}
RUNS_AT_START = {"aws_instance", "aws_launch_template", "aws_launch_configuration", "aws_spot_instance_request"}
WAS_MASKED = "This line held a secret. Pulli masked it before it stored the code. Take it out of the code."


class Refusal(Frozen):
    rule: str
    message: str
    line: int
    block: str | None = None


def _line(text: str, at: int) -> int:
    return text.count("\n", 0, at) + 1


def _in_text(code: str) -> Iterator[Refusal]:
    for found in SUPPRESSION.finditer(code):
        yield Refusal(
            rule="suppression", message="A comment tells a checker to skip a check.", line=_line(code, found.start())
        )
    for number, line in enumerate(code.splitlines(), 1):
        if MASK in line:
            yield Refusal(rule="secret", message=WAS_MASKED, line=number)
    for name, pattern in SECRETS:
        for found in pattern.finditer(code):
            line = _line(code, found.start()) + found[0][: len(found[0]) - len(found[0].lstrip())].count("\n")
            if MASK not in found[0]:
                yield Refusal(rule="secret", message=f"The code contains {name}.", line=line)


def refused_kind(kind: str) -> tuple[str, str] | None:
    if not kind.startswith(ALLOWED_PREFIXES):
        return "provider", f"{kind} needs a provider that is not on the allowed list."
    if kind in HIDES_RESOURCES:
        return "hidden_resources", f"{kind} creates resources that cannot be checked here."
    if kind in RUNS_CODE:
        return "runs_code", f"{kind} runs a program while Terraform plans or applies."
    if kind in KEEPS_SECRETS:
        return "secret", f"{kind} leaves a long-lived secret in the Terraform state."
    return None


def start_up_script(block: hcl.Block) -> int | None:
    if block.kind != "resource" or not RUNS_AT_START.intersection(block.labels[:1]):
        return None
    return hcl.line_of(block, "user_data") or hcl.line_of(block, "user_data_base64")


def _in_block(block: hcl.Block, ours: bool) -> Iterator[Refusal]:
    def refuse(rule: str, message: str, line: int | None = None) -> Refusal:
        return Refusal(rule=rule, message=message, line=line or block.line, block=block.address)

    kind = block.labels[0] if block.labels else ""
    if block.kind == "module":
        if ours:
            yield refuse("module", "Pulli writes no modules.")
        elif not is_local(source_of(block)):
            yield refuse("module", "Only modules of the same repository are allowed. This one comes from elsewhere.")
    elif block.kind not in ALLOWED_BLOCKS:
        yield refuse("block", f"Blocks of the kind {block.kind[:40]} are not allowed.")
    elif block.kind == "provider" and kind not in ALLOWED_PROVIDERS:
        yield refuse("provider", f"The provider {kind} is not on the allowed list.")
    elif block.kind == "provider" and hcl.line_of(block, "alias"):
        yield refuse("provider", "A second AWS provider is not allowed, because Pulli checks one region at a time.")
    elif block.kind == "data" and kind in {"external", "http"}:
        yield refuse("data_source", f"The {kind} data source can run programs or reach the internet.")
    elif block.kind in {"resource", "data"} and (refused := refused_kind(kind)):
        yield refuse(*refused)
    if block.kind == "variable" and re.search(NAMED, kind, re.IGNORECASE):
        for found in SECRET_DEFAULT.finditer(block.text):
            if MASK in found[0]:
                continue
            line = block.line + block.text.count("\n", 0, found.start())
            yield refuse("secret", f"The variable {kind[:40]} carries its secret in the code.", line)
    if ours and (line := start_up_script(block)):
        yield refuse("script", "Pulli writes no start-up scripts, because it cannot check them.", line)
    for found in READS_FILES.finditer(hcl.without_comments(block.text)):
        yield refuse("reads_files", f"{found[1]}() reads files from the machine that applies the code.")
    if line := hcl.line_of(block, "provisioner") or _nested(block, "provisioner"):
        yield refuse("provisioner", "Provisioners run commands on the machine that applies the code.", line)
    if block.kind == "terraform":
        if line := _nested(block, "backend") or _nested(block, "cloud"):
            yield refuse("backend", "The code picks its own state backend.", line)
        for source in re.finditer(r"source\s*=\s*\"([^\"]*)\"", block.text):
            if source[1] not in {"hashicorp/aws", "hashicorp/random"}:
                line = block.line + block.text.count("\n", 0, source.start())
                yield refuse("provider", f"The provider {source[1][:80]} is not on the allowed list.", line)


def _nested(block: hcl.Block, name: str) -> int | None:
    opening = rf"^[ \t]*+(?:dynamic[ \t]++)?\"?{name}(?![\w-])\"?[ \t]*+(?:\"[^\"\n]*\"|[\w-]++)?[ \t]*+\{{"
    found = re.search(opening, block.text, re.MULTILINE)
    return block.line + block.text.count("\n", 0, found.start()) if found else None


def _unreadable(code: str) -> list[str]:
    try:
        tree: dict[str, Any] = hcl2.loads(code)
    except LarkError:
        return []
    except RecursionError:
        return ["The brackets are nested too deeply to read."]
    except RuntimeError as error:
        found = re.search(r"Attribute (\w{1,60}) is already defined", str(error))
        name = found[1] if found else "One name"
        return [f"{name} is a setting and a block in the same place. Terraform refuses that."]
    seen: set[tuple[str, ...]] = {(block.kind, *block.labels[:1]) for block in hcl.blocks(code)}
    parsed: set[tuple[str, ...]] = set()
    for kind, items in tree.items():
        if kind.startswith("__"):
            continue
        for item in items if isinstance(items, list) else []:
            labels = (
                [label.strip('"') for label in item if not label.startswith("__")] if isinstance(item, dict) else []
            )
            labelled = kind in {"resource", "data", "ephemeral", "module", "provider"}
            parsed.add((kind, labels[0]) if labelled and labels else (kind,))
    seen |= {(block.kind,) for block in hcl.blocks(code)}
    return [f"The block {' '.join(name)[:80]} is written in a way that hides it." for name in sorted(parsed - seen)]


def _found(code: str, ours: bool) -> list[Refusal]:
    homes = folders(code)
    if ours and len(apart(code)) > 1:
        return [Refusal(rule="unreadable", message="A comment would move code out of sight.", line=1)]
    refusals = [
        *_in_text(code),
        *(item for blocks in homes.values() for block in blocks for item in _in_block(block, ours)),
    ]
    refusals += [
        Refusal(rule="provider", message="A module picks its own provider. Set it in the stack.", line=block.line)
        for home, blocks in homes.items()
        for block in blocks
        if home != "." and block.kind == "provider"
    ]
    for name, text in apart(code).items():
        line = line_in(code, name, 1) or 1
        refusals += [Refusal(rule="unreadable", message=message, line=line) for message in _unreadable(text)]
    return refusals


def screen(code: str, ours: bool = False) -> tuple[Refusal, ...]:
    if len(code.encode()) > MAX_BYTES:
        return (Refusal(rule="size", message=f"The code is larger than {MAX_BYTES // 1000} KB.", line=1),)
    try:
        return tuple(sorted(_found(code, ours), key=lambda item: item.line))
    except RecursionError:
        return (Refusal(rule="unreadable", message="The code is nested too deeply to read.", line=1),)
