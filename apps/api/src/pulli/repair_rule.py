from collections.abc import Sequence
from typing import Literal

from pulli.dots import DotResult, Finding
from pulli.jobs import Loss
from pulli.plan import Plan, managed
from pulli.shapes import Frozen


class Problem(Frozen):
    stage: Literal["model", "screen", "validate"]
    summary: str
    detail: str = ""
    line: int | None = None
    block: str | None = None


class Corrected(Frozen):
    address: str
    setting: str
    kept: bool


class Judged(Frozen):
    dots: tuple[DotResult, ...]
    held: tuple[str, ...]
    failed: tuple[str, ...]
    resources: tuple[str, ...]
    losses: tuple[Loss, ...]

    @property
    def open_dots(self) -> tuple[str, ...]:
        return tuple(item.dot for item in self.dots if item.state == "open")

    @property
    def closed(self) -> bool:
        return not self.open_dots and not self.losses


class Reason(Frozen):
    rule: str
    message: str


def key(finding: Finding) -> str:
    return f"{finding['tool']}:{finding['check']}@{finding['resource']}"


def tool_results(findings: list[Finding]) -> tuple[tuple[str, ...], tuple[str, ...]]:
    failed = {key(item) for item in findings if item["result"] != "pass"}
    held = {key(item) for item in findings if item["result"] == "pass"} - failed
    return tuple(sorted(held)), tuple(sorted(failed))


def judged(dots: tuple[DotResult, ...], findings: list[Finding], plan: Plan, losses: tuple[Loss, ...]) -> Judged:
    held, failed = tool_results(findings)
    resources = tuple(sorted(item["address"] for item in managed(plan)))
    return Judged(dots=dots, held=held, failed=failed, resources=resources, losses=losses)


def _checks_lost(before: Judged, after: Judged) -> list[str]:
    still_there = set(after.resources) & set(before.resources)
    gone_quiet = {name for name in set(before.held) - set(after.held) if name.split("@", 1)[1] in still_there}
    return sorted((set(before.held) & set(after.failed)) | gone_quiet)


def _unusable(problems: tuple[Problem, ...]) -> Reason:
    problem = problems[0]
    where = f" on line {problem.line}" if problem.line else ""
    said = {"model": "The answer was not usable", "screen": "It was refused", "validate": "It did not validate"}
    return Reason(rule="valid", message=f"{said[problem.stage]}: {problem.summary.rstrip('.')}{where}")


def _lost(loss: Loss) -> str:
    if loss.job == "exists":
        return f"It deleted {loss.resource}"
    return f"{loss.resource} would no longer {loss.does}"


def reasons_not_to_add(
    item_results: tuple[DotResult, ...], impossible: Sequence[str], added: bool
) -> tuple[Reason, ...]:
    if impossible:
        return tuple(Reason(rule="valid", message=text) for text in impossible)
    opened = [item.dot.replace("@", " on ") for item in item_results if item.state == "open"]
    if opened:
        return tuple(Reason(rule="whole", message=f"It would open {name}") for name in opened)
    return () if added else (Reason(rule="whole", message="It added nothing that the request asks for"),)


def reasons_to_reject(
    before: Judged | None,
    before_missing: tuple[Loss, ...],
    after: Judged | None,
    problems: tuple[Problem, ...],
) -> tuple[Reason, ...]:
    if after is None:
        return (_unusable(problems),)
    known = {(item.resource, item.job) for item in (before.losses if before else before_missing)}
    found = [
        Reason(rule="intact", message=_lost(item)) for item in after.losses if (item.resource, item.job) not in known
    ]
    if before is None:
        return tuple(found)
    found += [
        Reason(rule="held", message=f"{name.split(':', 1)[1].replace('@', ' on ')} held before and does not now")
        for name in _checks_lost(before, after)
    ]
    held = {item.dot for item in before.dots if item.state == "holds"}
    opened = {item.dot for item in after.dots if item.state == "open"}
    if not found:
        found += [
            Reason(rule="held", message=f"{dot.replace('@', ' on ')} held before and does not now")
            for dot in sorted(held & opened)
        ]
    return tuple(found)
