from datetime import date
from fnmatch import fnmatchcase
from typing import Any, override

import yaml
from pydantic import Field, ValidationError

from pulli.actions import Stopped, benchmark_of
from pulli.library import Library
from pulli.shapes import Frozen
from pulli.verdict import AcceptedRisk, Check, Verdict

FILE = ".pulli.yaml"
MAX_BYTES = 100_000


class Accepted(Frozen):
    stack: str = Field(min_length=1, max_length=300)
    control: str
    resource: str = Field(min_length=1, max_length=300)
    reason: str = Field(min_length=10, max_length=500)
    owner: str = Field(min_length=2, max_length=100)
    expires: date


class Rules(Frozen):
    benchmark: str | None = None
    stacks: tuple[str, ...] = Field(default=("**",), max_length=100)
    ignore: tuple[str, ...] = Field(default=(), max_length=100)
    accepted: tuple[Accepted, ...] = Field(default=(), max_length=500)

    def covers(self, folder: str) -> bool:
        return any(_fits(folder, item) for item in self.stacks) and not any(_fits(folder, item) for item in self.ignore)

    def apply(self, folder: str, found: Verdict, today: date) -> Verdict:
        risks = [item for item in self.accepted if _same(item.stack, folder) and item.expires >= today]
        return found.model_copy(update={"checks": tuple(_with_risk(check, risks) for check in found.checks)})


def _same(one: str, other: str) -> bool:
    return (one.strip("/").removeprefix("./") or ".") == other


def _fits(folder: str, pattern: str) -> bool:
    wanted = pattern.strip("/").removeprefix("./") or "."
    return wanted == "**" or fnmatchcase(folder, wanted) or folder.startswith(f"{wanted}/")


def _with_risk(check: Check, risks: list[Accepted]) -> Check:
    if check.state != "open":
        return check
    for item in risks:
        if item.control == check.control and item.resource == check.resource:
            return check.model_copy(
                update={
                    "state": "excepted",
                    "risk": AcceptedRisk(reason=item.reason, owner=item.owner, expires=item.expires),
                }
            )
    return check


class _NoAliases(yaml.SafeLoader):
    @override
    def compose_node(self, parent: Any, index: Any) -> Any:
        if self.check_event(yaml.events.AliasEvent):
            raise yaml.YAMLError("aliases are not allowed")
        return super().compose_node(parent, index)


def _said(error: ValidationError) -> str:
    first = error.errors()[0]
    return f"{'.'.join(str(part) for part in first['loc'])}: {first['msg']}"


def read_rules(text: str | None, library: Library) -> Rules:
    if text is None:
        return Rules()
    next_step = "Correct it, and look at docs/gate.md for an example."
    if len(text) > MAX_BYTES:
        raise Stopped(f"{FILE} is larger than {MAX_BYTES // 1000} KB", next_step)
    try:
        rules = Rules.model_validate(yaml.load(text, _NoAliases) or {})  # noqa: S506
    except ValidationError as error:
        raise Stopped(f"{FILE} cannot be used. {_said(error)}", next_step) from error
    except (yaml.YAMLError, RecursionError, ValueError) as error:
        raise Stopped(f"{FILE} is not valid YAML", next_step) from error
    for item in rules.accepted:
        if item.control not in library.controls:
            raise Stopped(f"{FILE} names {item.control[:80]}, and Pulli has no such control", next_step)
    if rules.benchmark:
        benchmark_of(library, rules.benchmark)
    return rules
