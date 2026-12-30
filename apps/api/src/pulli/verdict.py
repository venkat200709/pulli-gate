from collections.abc import Sequence
from datetime import date
from typing import Any, Literal

from pydantic import Field

from pulli.dots import Dot, DotResult
from pulli.events import CodeChecked, Event
from pulli.intake import File
from pulli.library import Library
from pulli.names import RUN_ID
from pulli.places import Place, Places
from pulli.plan import without_index
from pulli.shapes import Frozen
from pulli.state import RunState

State = Literal["holds", "open", "excepted"]


class AcceptedRisk(Frozen):
    reason: str
    owner: str
    expires: date


class Check(Frozen):
    control: str
    title: str
    number: str
    resource: str
    state: State
    when_open: str
    found: tuple[str, ...] = ()
    place: Place | None = None
    risk: AcceptedRisk | None = None


class Fault(Frozen):
    summary: str
    detail: str = ""
    place: Place | None = None


class Verdict(Frozen):
    run: str = Field(pattern=RUN_ID)
    name: str
    benchmark: str
    checks: tuple[Check, ...]
    faults: tuple[Fault, ...] = ()
    missing: tuple[str, ...] = ()
    advice: tuple[str, ...] = ()
    uncovered: tuple[str, ...] = ()
    scripts: tuple[str, ...] = ()
    tools: dict[str, str] = Field(default_factory=dict[str, str])
    repairable: bool = True

    @property
    def open(self) -> tuple[Check, ...]:
        return tuple(item for item in self.checks if item.state == "open")

    @property
    def accepted(self) -> tuple[Check, ...]:
        return tuple(item for item in self.checks if item.state == "excepted")

    @property
    def passes(self) -> bool:
        return not self.faults and not self.open and not self.missing

    @property
    def closed(self) -> bool:
        return self.passes and not self.accepted

    @property
    def headline(self) -> str:
        total = len(self.checks)
        if self.faults:
            return "Pulli cannot check this code"
        if self.open:
            return f"{len(self.open)} of {_checks(total)} {'is' if len(self.open) == 1 else 'are'} open"
        if self.missing:
            return "Something that you asked for is missing"
        if self.accepted:
            left = total - len(self.accepted)
            return f"{left} of {_checks(total)} hold, and the risk of {len(self.accepted)} is accepted"
        if not total:
            return "None of Pulli's checks is about this code"
        return "Its one check holds" if total == 1 else f"All {total} checks hold"


def _checks(many: int) -> str:
    return "1 check" if many == 1 else f"{many} checks"


def _check(library: Library, dot: Dot, result: DotResult | None, places: Places) -> Check:
    control = library.controls[dot.control]
    failed = [item for item in result.evidence if item.result != "pass"] if result else []
    line = next((item.line for item in failed if item.line), None)
    said = dict.fromkeys(item.says for item in failed if item.says)
    return Check(
        control=dot.control,
        title=dot.title,
        number=dot.number,
        resource=dot.resource,
        state=result.state if result else "open",
        when_open=control.when_open,
        found=tuple(said or [f"{item.check} gave no result" for item in failed]),
        place=places.of(line) or places.block(without_index(dot.resource)),
    )


def _faults(state: RunState, places: Places) -> tuple[Fault, ...]:
    if state.outside:
        return (Fault(summary=state.outside.message.rstrip(".")),)
    standing = state.standing
    if standing.judged:
        return ()
    return tuple(
        Fault(summary=item.summary.rstrip("."), detail=item.detail, place=places.of(item.line))
        for item in standing.problems
    )


def advice_of(events: Sequence[Event], number: int) -> tuple[str, ...]:
    checked = [item.payload for item in events if isinstance(item.payload, CodeChecked)]
    given = next((item.advice for item in reversed(checked) if item.round == number), ())
    return tuple(f"{item.name.rstrip('.')}, {item.resource}" for item in given)


def verdict(
    library: Library,
    state: RunState,
    report: dict[str, Any] | None,
    files: Sequence[File],
    events: Sequence[Event] = (),
) -> Verdict:
    standing = state.standing
    places = Places(files, standing.code or "")
    results = {item.dot: item for item in standing.judged.dots} if standing.judged else {}
    known = report or {}
    return Verdict(
        run=state.id,
        name=state.request,
        benchmark=state.benchmark,
        checks=tuple(_check(library, dot, results.get(dot.id), places) for dot in state.dots or ()),
        faults=_faults(state, places),
        missing=tuple(loss.message for loss in standing.judged.losses) if standing.judged else (),
        advice=advice_of(events, standing.number),
        uncovered=tuple(item["title"] for item in known.get("not_covered_yet", ())),
        scripts=standing.scripts_unread,
        tools=known.get("tools", {}),
        repairable=state.given is None or state.given.is_plain,
    )
