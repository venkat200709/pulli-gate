from typing import Any

from pulli import hcl
from pulli.intent import IntentSpec
from pulli.modules import apart, folders, line_in, together
from pulli.plan import Plan
from pulli.repair_rule import Corrected, Problem
from pulli.sandbox import OnStep, Sandbox, SandboxTimeout, ToolFault
from pulli.shapes import Frozen

ABOUT_THE_CODE = {"limits", "init", "validate", "plan", "resolve"}
SETTINGS = """terraform {{
  required_version = ">= 1.9"

  required_providers {{
    aws = {{
      source  = "hashicorp/aws"
      version = "~> 6.75"
    }}
  }}
}}

provider "aws" {{
  region = "{region}"
}}
"""


def tidy(code: str) -> str:
    ours = [item for item in hcl.blocks(code) if item.kind == "terraform" or item.address == "provider.aws"]
    return hcl.without(code, ours) if ours else code


class Validated(Frozen):
    code: str
    plan: Plan | None
    problems: tuple[Problem, ...]
    corrected: tuple[Corrected, ...] = ()


def settings_file(intent: IntentSpec) -> str:
    return SETTINGS.format(region=intent.region)


def _problem(code: str, item: dict[str, Any]) -> Problem:
    line = line_in(code, item["file"], item["line"])
    return Problem(stage="validate", summary=item["summary"], detail=item["detail"], line=line, block=item["block"])


def _repeated(code: str) -> tuple[Problem, ...]:
    problems: list[Problem] = []
    for blocks in folders(code).values():
        seen: set[str] = set()
        for block in blocks:
            if block.kind in {"resource", "data"} and block.address in seen:
                summary = f"{block.address} is declared more than once"
                problems.append(Problem(stage="validate", summary=summary, line=block.line, block=block.address))
            seen.add(block.address)
    return tuple(problems)


async def validate(sandbox: Sandbox, region: str, code: str, on_step: OnStep) -> Validated:
    if repeated := _repeated(code):
        return Validated(code=code, plan=None, problems=repeated)
    files = {**apart(code), "providers.tf": SETTINGS.format(region=region)}
    try:
        result = await sandbox.run("validate", {"files": files}, on_step)
    except SandboxTimeout as error:
        return Validated(code=code, plan=None, problems=(Problem(stage="validate", summary=str(error)),))
    if result["ok"]:
        shown = together({name: result["files"][name] for name in apart(code)})
        return Validated(code=shown, plan=result["plan"], problems=())
    problems = tuple(_problem(code, item) for item in result["problems"][:5])
    if result["failed_stage"] not in ABOUT_THE_CODE or not problems:
        raise ToolFault(f"Pulli could not plan this code, at {result['failed_stage']}: {result['error'][-300:]}")
    return Validated(code=code, plan=None, problems=problems)
