import hashlib
import io
import json
import zipfile
from typing import Any

from pulli.events import CodeWritten, Event, IntentAsked, IntentRead, Outcome, StageFinished
from pulli.intake import split
from pulli.library import Library, Unchecked
from pulli.seal import Kolam, seal
from pulli.stages.validate import settings_file
from pulli.state import RunState

EPOCH = (2026, 1, 1, 0, 0, 0)


def outcome(state: RunState) -> Outcome:
    judged = state.standing.judged
    if judged is None:
        return "invalid"
    return "closed" if judged.closed else "open"


def files_of(state: RunState) -> dict[str, str]:
    assert state.intent is not None
    settings = (state.given.settings.strip() if state.given else "") or settings_file(state.intent).strip()
    files = split(state.standing.code or "")
    return {
        **files,
        "providers.tf": "\n\n".join(filter(None, [settings, files.get("providers.tf", "").strip()])) + "\n",
    }


def _uses(events: list[Event]) -> list[dict[str, Any]]:
    kinds = (CodeWritten, IntentRead, IntentAsked)
    return [item.payload.use.model_dump() for item in events if isinstance(item.payload, kinds) and item.payload.use]


def _concerns(item: Unchecked, kinds: set[str], benchmark: str) -> bool:
    return benchmark in item.numbers and bool(kinds & set(item.applies_to) if kinds else not item.applies_to)


def _unchecked(items: tuple[Unchecked, ...], kinds: set[str], benchmark: str) -> list[dict[str, str]]:
    return [
        {"number": item.numbers[benchmark], "title": item.title, "why": item.why}
        for item in items
        if _concerns(item, kinds, benchmark)
    ]


def report(library: Library, state: RunState, events: list[Event], tools: dict[str, str]) -> dict[str, Any]:
    assert state.intent is not None
    standing = state.standing
    results = {item.dot: item for item in standing.judged.dots} if standing.judged else {}
    kinds = {item.type for item in state.intent.resources} | {dot.resource.split(".")[0] for dot in state.dots or ()}
    return {
        "run": state.id,
        "request": state.request,
        "outcome": outcome(state),
        "benchmark": {"id": state.benchmark, "title": library.benchmarks[state.benchmark].title},
        "started": events[0].at.isoformat(),
        "intent": state.intent.model_dump(mode="json"),
        "checks": [
            {
                **dot.model_dump(),
                "summary": library.controls[dot.control].summary,
                "reviewed_by": library.controls[dot.control].reviewed_by,
                "state": results[dot.id].state if dot.id in results else "open",
                "evidence": [item.model_dump() for item in results[dot.id].evidence] if dot.id in results else [],
            }
            for dot in state.dots or ()
        ],
        "not_visible_from_code": _unchecked(library.not_visible, kinds, state.benchmark),
        "not_covered_yet": _unchecked(library.not_covered, kinds, state.benchmark),
        "about_the_account": len([item for item in library.not_visible if _concerns(item, set(), state.benchmark)]),
        "keys_from_outside": list(standing.keys_from_outside),
        "buckets_from_outside": list(standing.buckets_from_outside),
        "submitted": {"files": list(state.given.files), "masked_lines": list(state.given.masked)}
        if state.given
        else None,
        "missing": [loss.message for loss in standing.judged.losses] if standing.judged else [],
        "rounds": [
            {
                "round": item.number,
                "accepted": item.accepted,
                "reasons": [reason.message for reason in item.reasons],
                "problems": [problem.model_dump() for problem in item.problems],
                "open": len(item.judged.open_dots) if item.judged else None,
            }
            for item in state.rounds
        ],
        "delivered_round": standing.number,
        "files": {name: hashlib.sha256(text.encode()).hexdigest() for name, text in files_of(state).items()},
        "tools": tools,
        "library": library.version,
        "model_calls": _uses(events),
        "stage_seconds": [
            item.payload.model_dump(exclude={"type"}) for item in events if isinstance(item.payload, StageFinished)
        ],
    }


def headline(state: RunState) -> str:
    total = len(state.dots or ())
    judged = state.standing.judged
    if judged is None:
        return "The code did not validate"
    left = len(judged.open_dots)
    return f"All {total} checks hold" if not left else f"{left} of {total} checks {'is' if left == 1 else 'are'} open"


def bundle(
    kolam: Kolam, state: RunState, told: dict[str, Any], events: list[Event], plan: bytes | None, findings: bytes | None
) -> bytes:
    judged = state.standing.judged
    opened = set(judged.open_dots) if judged else {dot.id for dot in state.dots or ()}
    files: dict[str, bytes] = {name: text.encode() for name, text in files_of(state).items()}
    files["report.json"] = json.dumps(told, indent=2).encode()
    if state.dots:
        states = ["open" if dot.id in opened else "holds" for dot in state.dots]
        files["seal.svg"] = seal(kolam, state.id, states, headline(state)).encode()
    files["events.jsonl"] = "".join(item.model_dump_json() + "\n" for item in events).encode()
    files |= {name: body for name, body in (("plan.json", plan), ("findings.json", findings)) if body is not None}
    sums = "".join(f"{hashlib.sha256(body).hexdigest()}  {name}\n" for name, body in sorted(files.items()))
    files["SHA256SUMS"] = sums.encode()
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, body in sorted(files.items()):
            archive.writestr(zipfile.ZipInfo(f"{state.id}/{name}", EPOCH), body)
    return out.getvalue()
