import hashlib
import json
from collections.abc import Iterable, Sequence
from typing import Any
from urllib.parse import quote

from pulli.library import Library
from pulli.places import Place, within
from pulli.recipe import VERSION
from pulli.verdict import Check, Fault, Verdict

SCHEMA = "https://docs.oasis-open.org/sarif/sarif/v2.1.0/errata01/os/schemas/sarif-schema-2.1.0.json"
NOT_CHECKED = "not-checked"


def _print(*parts: str) -> dict[str, str]:
    return {"primaryLocationLineHash": f"{hashlib.sha256(chr(10).join(parts).encode()).hexdigest()[:16]}:1"}


def _location(folder: str, place: Place) -> list[dict[str, Any]]:
    uri = within(folder, place.file)
    region = {"startLine": place.line}
    return [{"physicalLocation": {"artifactLocation": {"uri": quote(uri)}, "region": region}}]


def _check(check: Check, folder: str, first: Place) -> dict[str, Any]:
    said = " ".join(f"{text.rstrip('.')}." for text in check.found)
    result: dict[str, Any] = {
        "ruleId": check.control,
        "level": "error" if check.state == "open" else "note",
        "message": {"text": f"{check.resource}: {check.when_open} {said}".strip()},
        "locations": _location(folder, check.place or first),
        "partialFingerprints": _print(folder, check.control, check.resource),
        "properties": {"resource": check.resource, "cis": check.number},
    }
    if risk := check.risk:
        said = f"{risk.reason} Accepted by {risk.owner} until {risk.expires}."
        result["suppressions"] = [{"kind": "external", "status": "accepted", "justification": said}]
    return result


def _fault(fault: Fault, folder: str, first: Place) -> dict[str, Any]:
    return {
        "ruleId": NOT_CHECKED,
        "level": "error",
        "message": {"text": f"{fault.summary}. {fault.detail}".strip()},
        "locations": _location(folder, fault.place or first),
        "partialFingerprints": _print(folder, NOT_CHECKED, fault.summary),
    }


def _rules(library: Library, benchmark: str) -> list[dict[str, Any]]:
    found = library.benchmarks[benchmark]
    rules = [
        {
            "id": item.slug,
            "name": "".join(word.capitalize() for word in item.slug.split("-")),
            "shortDescription": {"text": item.title},
            "fullDescription": {"text": item.summary},
            "help": {"text": f"{item.when_open} It is number {item.numbers[benchmark]} of the {found.title}."},
            "helpUri": found.link,
            "defaultConfiguration": {"level": "error"},
            "properties": {"tags": ["security", f"{benchmark}/{item.numbers[benchmark]}"]},
        }
        for item in library.controls.values()
        if benchmark in item.numbers
    ]
    not_checked = {
        "id": NOT_CHECKED,
        "name": "NotChecked",
        "shortDescription": {"text": "Pulli cannot check this code"},
        "fullDescription": {"text": "Terraform does not accept the code, or it holds something that Pulli refuses."},
        "defaultConfiguration": {"level": "error"},
    }
    return [*rules, not_checked]


def sarif(library: Library, benchmark: str, verdicts: Sequence[tuple[str, Verdict, Iterable[str]]]) -> bytes:
    stacks = [(folder, found, Place(file=min(names, default="main.tf"), line=1)) for folder, found, names in verdicts]
    results = [
        *(_fault(item, folder, first) for folder, found, first in stacks for item in found.faults),
        *(_check(item, folder, first) for folder, found, first in stacks for item in (*found.open, *found.accepted)),
    ]
    rules = _rules(library, benchmark)
    places = {rule["id"]: at for at, rule in enumerate(rules)}
    run = {
        "tool": {"driver": {"name": "Pulli", "semanticVersion": VERSION, "rules": rules}},
        "columnKind": "utf16CodeUnits",
        "results": [{**result, "ruleIndex": places[result["ruleId"]]} for result in results],
        "properties": {"benchmark": benchmark, "library": library.version, "runs": [item.run for _, item, _ in stacks]},
    }
    return json.dumps({"$schema": SCHEMA, "version": "2.1.0", "runs": [run]}, indent=2).encode()
