import json
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from urllib.parse import quote

from pulli.gate.result import GateResult, Note, Stack
from pulli.gate.rules import FILE
from pulli.library import Library
from pulli.places import Place, within
from pulli.saying import plain
from pulli.verdict import Check

MARK = "<!-- pulli-gate -->"
MOST_ROWS = 60
MOST_COPIED = 10
MOST_LETTERS = 60_000
NOTES: dict[Note, str] = {
    "rules_changed": "This pull request changes `.pulli.yaml`. The rules used here come from the branch it goes into, "
    "so the new ones count after the merge. Read them as carefully as code.",
    "workflow_changed": "**This pull request changes `.github`.** The workflows there decide whether this check runs, "
    "and what it says. Read that change before you trust the result.",
}


@dataclass(frozen=True)
class Links:
    repository: str
    commit: str
    run: str | None = None
    seals: Mapping[str, str] = field(default_factory=dict[str, str])


def notes_on(changed: Collection[str]) -> tuple[Note, ...]:
    found: list[Note] = ["rules_changed"] if FILE in changed else []
    if any(path.startswith(".github/") for path in changed):
        found.append("workflow_changed")
    return tuple(found)


def code(text: str, most: int = 200) -> str:
    said = plain(text, most).replace("`", "'").replace("|", "\\|")
    return f"`{said or ' '}`"


def _checks(many: int) -> str:
    return "1 check" if many == 1 else f"{many} checks"


def headline(result: GateResult) -> str:
    total, open_, accepted = result.counted
    if result.trouble:
        return "Not checked"
    if not result.stacks:
        return "Nothing to check. No Terraform changed"
    unread = len([item for item in result.stacks if item.verdict.faults])
    if unread and not open_:
        return f"Not ready to merge. Pulli cannot check {'this' if len(result.stacks) == 1 else 'all of this'}"
    if open_:
        said = f"Not ready to merge. {open_} of {_checks(total)} {'is' if open_ == 1 else 'are'} open"
        stacks = "1 stack" if unread == 1 else f"{unread} stacks"
        return f"{said}, and Pulli cannot check {stacks}" if unread else said
    if accepted:
        return f"Ready to merge. {total - accepted} of {_checks(total)} hold, and the risk of {accepted} is accepted"
    if not total:
        return "Ready to merge. None of Pulli's checks is about this code"
    return f"Ready to merge. {'Its one check holds' if total == 1 else f'All {total} checks hold'}"


def _where(folder: str, place: Place | None, links: Links | None, said: str) -> str:
    if place is None:
        return said
    path = within(folder, place.file)
    line = f"{code(path if place.file.startswith('../') else place.file)} line {place.line}"
    if links:
        line = f"[{line}]({links.repository}/blob/{quote(links.commit)}/{quote(path)}#L{place.line})"
    return f"{said}<br>{line}" if said else line


def _row(library: Library, benchmark: str, folder: str, check: Check, links: Links | None) -> str:
    control = library.controls[check.control]
    said = f"**{control.title}.** {control.when_open}"
    if risk := check.risk:
        accepted = f"{code(risk.owner)} accepted this risk until {risk.expires}"
        said = f"**{control.title}.** {accepted}: {code(risk.reason, 500)}"
    number = control.numbers.get(benchmark, "")
    return f"| {said} | {_where(folder, check.place, links, code(check.resource))} | {number} |"


def _table(title: str, rows: list[str]) -> list[str]:
    if not rows:
        return []
    more = len(rows) - MOST_ROWS
    said = ["", f"| {title} | Where | CIS |", "|---|---|---|", *rows[:MOST_ROWS]]
    return [*said, "", f"And {more} more, in the evidence."] if more > 0 else said


def _seal(stack: Stack, links: Links | None) -> list[str]:
    address = links.seals.get(stack.verdict.run) if links else None
    if not address:
        return []
    total = len(stack.verdict.checks)
    holds = len([check for check in stack.verdict.checks if check.state == "holds"])
    said = f"The kolam of run {stack.verdict.run}. {holds} of {_checks(total)} hold."
    return ["", f'<img src="{address}" alt="{said}" width="220">']


def _stack(library: Library, benchmark: str, stack: Stack, links: Links | None) -> list[str]:
    found, folder = stack.verdict, stack.folder
    lines = ["", f"#### {code(folder)}", *_seal(stack, links)]
    for fault in found.faults[:5]:
        lines += ["", f"**Pulli cannot check this.** {_where(folder, fault.place, links, code(fault.summary, 300))}"]
        lines += [f"<br>{code(fault.detail, 500)}"] if fault.detail else []
    if found.faults:
        ignored = f"ignore: [{json.dumps(plain(folder), ensure_ascii=False)}]"
        lines += ["", f"Pulli checks plain stacks for AWS. {code(ignored)} in {code(FILE)} leaves this folder out."]
    lines += _table("Open", [_row(library, benchmark, folder, check, links) for check in found.open])
    lines += _table("Accepted risk", [_row(library, benchmark, folder, check, links) for check in found.accepted])
    held = [check for check in found.checks if check.state == "holds"]
    if held:
        listed = [f"- {library.controls[item.control].title}, {code(item.resource)}" for item in held[:MOST_ROWS]]
        lines += ["", f"<details><summary>{_held(len(held))}</summary>", "", *listed, "", "</details>"]
    if found.scripts:
        named = ", ".join(code(name) for name in found.scripts[:MOST_COPIED])
        lines += ["", f"Pulli does not check what a server runs when it starts. Read that yourself: {named}"]
    if found.open:
        asked = "." if folder == "." else folder
        way = f"change the code or run {code(f'pulli fix {asked}')}" if found.repairable else "change the code"
        lines += ["", f"To close the line, {way}. Then read what changed, and push it."]
        lines += _instead(folder, found.open)
    return lines


def _instead(folder: str, open_: tuple[Check, ...]) -> list[str]:
    listed = [
        f"  - stack: {json.dumps(plain(folder), ensure_ascii=False)}\n    control: {item.control}\n"
        f"    resource: {json.dumps(plain(item.resource), ensure_ascii=False)}\n    reason:\n    owner:\n    expires:"
        for item in open_[:MOST_COPIED]
    ]
    said = "A person can accept a risk. Merge this into `.pulli.yaml` first, in a pull request of its own:"
    summary = "<details><summary>Accept a risk instead</summary>"
    return ["", summary, "", said, "", "```yaml", "accepted:", *listed, "```", "", "</details>"]


def _held(many: int) -> str:
    return "1 check holds" if many == 1 else f"{many} checks hold"


def summary(library: Library, result: GateResult, links: Links | None = None) -> str:
    lines = [f"### {headline(result)}"]
    if result.trouble:
        lines += ["", f"{code(result.trouble, 500)} {code(result.next_step, 500) if result.next_step else ''}".rstrip()]
    for note in result.notes:
        lines += ["", NOTES[note]]
    for stack in result.stacks:
        lines += _stack(library, result.benchmark, stack, links)
    title = library.benchmarks[result.benchmark].title
    source = f" [The evidence]({links.run}) is kept with the run." if links and links.run else ""
    lines += ["", f"<sub>Checked against the {title}, as far as code can show it.{source}</sub>"]
    said = "\n".join(lines) + "\n"
    if len(said) > MOST_LETTERS:
        return f"### {headline(result)}\n\nThe list is too long for one comment. It is in the evidence of the run.\n"
    return said


def body(library: Library, result: GateResult, links: Links) -> str:
    return f"{MARK}\n{summary(library, result, links)}"
