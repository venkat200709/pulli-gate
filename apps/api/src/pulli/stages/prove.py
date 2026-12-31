import hashlib
import io
import json
import re
import zipfile
from typing import Any

from pulli import hcl, wishes
from pulli.events import CodeWritten, Event, IntentAsked, IntentRead, NotAdded, Outcome, StageFinished
from pulli.intake import split
from pulli.invented import invented
from pulli.library import Library, Unchecked
from pulli.plan import kind_of
from pulli.seal import Kolam, seal
from pulli.stages.validate import settings_file
from pulli.state import RunState

EPOCH = (2026, 1, 1, 0, 0, 0)
NO_WAY = "Pulli knows no way to build it that keeps every check closed"
RIGHTS = {"access", "permission", "permissions", "read", "reads", "rights", "write", "writes"}
SETTING = r"(?m)^ {2}(\w+)\s*[={]"
ADDRESS_RANGE = "the address range "
NOT_TAKEN = "Terraform does not take it there, or not with the value that was asked for"
NO_TRIES_LEFT = "Pulli ran out of tries"
NOT_CLOSED = "The rest of the stack has to be closed first"


def outcome(state: RunState) -> Outcome:
    judged = state.standing.judged
    if judged is None:
        return "invalid"
    return "closed" if judged.closed else "open"


def _why(state: RunState, wish: wishes.Wish) -> str:
    tried = [item for item in state.rounds if wish.id in item.adds and item.accepted is False and item.reasons]
    if tried:
        return tried[-1].reasons[0].message
    closed = state.standing.judged is not None and state.standing.judged.closed
    return NO_TRIES_LEFT if closed else NOT_CLOSED


def _rights(code: str) -> list[hcl.Block]:
    return [
        block for block in hcl.blocks(code) if "aws_iam_role_policy" in block.labels and block.address[-4:] == "_may"
    ]


def _there(name: str, state: RunState) -> bool:
    code = state.standing.code or ""
    if name.startswith(ADDRESS_RANGE):
        return name.removeprefix(ADDRESS_RANGE) in code
    if re.search(rf'"{re.escape(name)}"', code) or f'"{name.lower().replace(" ", "_")}" {{' in code:
        return True
    kinds = [set(block.labels[0].split("_")) for block in hcl.blocks(code) if block.kind == "resource"]
    words = set(name.lower().replace("_", " ").split()) - wishes.FILLERS
    if words & RIGHTS and any(all(word in block.text for word in words - RIGHTS) for block in _rights(code)):
        return True
    return len(words) > 1 and any(words <= kind for kind in kinds)


def _settings(state: RunState) -> dict[str, set[str]]:
    return {block.address: set(re.findall(SETTING, block.text)) for block in hcl.blocks(state.standing.code or "")}


def _said(request: str, name: str) -> bool:
    said = set(re.findall(r"[a-z0-9]+", request.lower()))
    return "_" in name and all({word, word.removesuffix("s")} & said for word in name.split("_"))


def _corrected(state: RunState) -> list[NotAdded]:
    final = _settings(state)
    return [
        NotAdded(what=f"{item.setting} on {item.address}", why=NOT_TAKEN)
        for turn in state.rounds
        if turn.accepted is not False
        for item in turn.corrected
        if item.address in final and item.setting not in final[item.address] and _said(state.request, item.setting)
    ]


def _dropped(state: RunState) -> list[NotAdded]:
    final = _settings(state)
    extras = {item.address for item in (state.intent.extras if state.intent else ())}
    found: dict[str, NotAdded] = {}
    for item in state.rounds:
        if not item.adds or item.accepted is not False:
            continue
        why = item.reasons[0].message if item.reasons else NO_WAY
        for block in hcl.blocks(item.code or ""):
            if block.address not in extras or block.address not in final:
                continue
            for name in sorted(set(re.findall(SETTING, block.text)) - final[block.address]):
                if _said(state.request, name):
                    what = f"{name} on {block.address}"
                    found[what] = NotAdded(what=what, why=why)
    return list(found.values())


def left_out(state: RunState) -> tuple[NotAdded, ...]:
    if state.intent is None:
        return ()
    unmet = wishes.unmet(state.intent, state.standing.code or "")
    named = [NotAdded(what=name, why=NO_WAY) for name in state.intent.left_out if not _there(name, state)]
    missing = [NotAdded(what=wishes.said(wish), why=_why(state, wish)) for wish in unmet]
    settings = {item.what: item for item in (*_corrected(state), *_dropped(state))}
    return (*named, *missing, *settings.values())


def made_up(state: RunState) -> tuple[str, ...]:
    return invented(state.request, state.standing.code or "") if state.given is None else ()


def without_a_check(state: RunState) -> tuple[str, ...]:
    seen = {dot.resource.split("[")[0] for dot in state.dots or ()}
    code = state.standing.code or ""
    extras = state.intent.extras if state.intent else ()
    return tuple(item.address for item in extras if item.address not in seen and wishes.met(item, code))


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
    kinds = {item.type for item in state.intent.resources} | {kind_of(dot.resource) for dot in state.dots or ()}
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
        "scripts_unread": list(standing.scripts_unread),
        "submitted": {"files": list(state.given.files), "masked_lines": list(state.given.masked)}
        if state.given
        else None,
        "left_out": [item.model_dump() for item in left_out(state)],
        "without_a_check": list(without_a_check(state)),
        "made_up": list(made_up(state)),
        "missing": [loss.message for loss in standing.judged.losses] if standing.judged else [],
        "rounds": [
            {
                "round": item.number,
                "accepted": item.accepted,
                "adds": list(item.adds),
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
        "recipe": state.recipe.model_dump() if state.recipe else None,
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
    files: dict[str, bytes] = {name.replace("../", "parent/"): text.encode() for name, text in files_of(state).items()}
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
