from collections.abc import Iterable, Sequence
from typing import Any, Literal

from pulli import hcl
from pulli.intent import IntentSpec
from pulli.library import Check, Control, Library
from pulli.modules import scoped
from pulli.plan import Plan, attached, kind_of, managed, without_index
from pulli.shapes import Frozen

Finding = dict[str, Any]


class Dot(Frozen):
    id: str
    control: str
    title: str
    number: str
    resource: str


class Evidence(Frozen):
    tool: str
    check: str
    resource: str
    result: Literal["pass", "fail", "skip", "missing"]
    line: int | None = None
    says: str | None = None


class DotResult(Frozen):
    dot: str
    state: Literal["holds", "open"]
    evidence: tuple[Evidence, ...]


class Advice(Frozen):
    tool: str
    check: str
    name: str
    resource: str
    line: int | None = None


def dots_for(library: Library, benchmark: str, address: str) -> list[Dot]:
    return [
        Dot(
            id=f"{control.slug}@{address}",
            control=control.slug,
            title=control.title,
            number=control.numbers[benchmark],
            resource=address,
        )
        for control in library.for_type(kind_of(address), benchmark)
    ]


def fixed(library: Library, benchmark: str, intent: IntentSpec) -> tuple[Dot, ...]:
    addresses = [name for part in intent.resources for name in library.patterns.addresses(intent, part)]
    return tuple(dot for address in dict.fromkeys(addresses) for dot in dots_for(library, benchmark, address))


def newcomers(library: Library, benchmark: str, plan: Plan, known: Iterable[Dot]) -> tuple[Dot, ...]:
    ids = {dot.id for dot in known}
    found = [dot for item in managed(plan) for dot in dots_for(library, benchmark, item["address"])]
    return tuple(dot for dot in found if dot.id not in ids)


def _targets(check: Check, address: str, plan: Plan) -> list[str]:
    if check.through is None:
        return [address]
    return [item["address"] for item in attached(plan, check.through, address)]


def _line(
    check: Check, address: str, where: str | None, target: str, plan: Plan, code: dict[str, hcl.Block]
) -> int | None:
    homes = [where or target]
    if check.written_in and not where:
        homes = [item["address"] for item in attached(plan, check.written_in, address)]
        homes += [
            name
            for name, block in code.items()
            if block.kind == "data"
            and any(
                hcl.mentions(code[home], block.local) and code[home].prefix == block.prefix
                for home in homes
                if home in code
            )
        ]
    for home in homes:
        block = code.get(without_index(home))
        if block and check.line and (line := hcl.line_of(block, check.line)):
            return line
    block = code.get(without_index(homes[0] if homes else address)) or code.get(without_index(address))
    return block.line if block else None


def _evidence(
    check: Check, address: str, plan: Plan, findings: Sequence[Finding], code: dict[str, hcl.Block]
) -> list[Evidence]:
    found = [
        Evidence(
            tool=check.tool,
            check=check.id,
            resource=item.get("where") or target,
            result=item["result"],
            line=_line(check, address, item.get("where"), target, plan, code),
            says=None if item["result"] == "pass" else item.get("message") or item.get("name"),
        )
        for target in _targets(check, address, plan)
        for item in findings
        if item["tool"] == check.tool and item["check"] == check.id and item["resource"] == target
    ]
    missing = Evidence(
        tool=check.tool,
        check=check.id,
        resource=address,
        result="missing",
        line=_line(check, address, None, address, plan, code),
    )
    return found or [missing]


def judge_dot(
    control: Control, dot: Dot, plan: Plan, findings: Sequence[Finding], code: dict[str, hcl.Block]
) -> DotResult:
    evidence = tuple(item for check in control.checks for item in _evidence(check, dot.resource, plan, findings, code))
    holds = all(item.result == "pass" for item in evidence)
    return DotResult(dot=dot.id, state="holds" if holds else "open", evidence=evidence)


def judge(
    library: Library, dots: Iterable[Dot], plan: Plan, findings: Sequence[Finding], code: str
) -> tuple[DotResult, ...]:
    blocks = {block.address: block for block in scoped(code)}
    return tuple(judge_dot(library.controls[dot.control], dot, plan, findings, blocks) for dot in dots)


def advice(library: Library, benchmark: str, findings: Sequence[Finding], code: str) -> tuple[Advice, ...]:
    answered = library.answered(benchmark)
    lines = {block.address: block.line for block in scoped(code)}
    return tuple(
        Advice(
            tool=item["tool"],
            check=item["check"],
            name=item.get("name") or item.get("message", ""),
            resource=item["resource"],
            line=lines.get(without_index(item["resource"])),
        )
        for item in findings
        if item["result"] == "fail" and item["check"] not in answered
    )
