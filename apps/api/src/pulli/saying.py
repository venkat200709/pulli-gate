import re
from collections.abc import Iterable

from pulli.actions import Result
from pulli.verdict import Check, Verdict

UNSEEN = re.compile(r"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2060-\u2069\ufeff]+")
STATE = {"open": "Open", "excepted": "Accepted", "holds": "Holds"}


def plain(text: str, most: int = 300) -> str:
    said = UNSEEN.sub(" ", text).replace("##[", "## [").strip()
    return said if len(said) <= most else f"{said[: most - 1]}…"


def _where(check: Check) -> str:
    return f", {check.place.file} line {check.place.line}" if check.place else ""


def _check(check: Check) -> list[str]:
    lines = [f"  {STATE[check.state]}  {check.title} (CIS {check.number})", f"        {check.resource}{_where(check)}"]
    if check.risk:
        lines.append(f"        {check.risk.owner} accepted the risk until {check.risk.expires}: {check.risk.reason}")
    else:
        lines.append(f"        {check.when_open}")
    return [plain_line(line) for line in lines]


def plain_line(line: str) -> str:
    indent = len(line) - len(line.lstrip(" "))
    return " " * indent + plain(line)


def _listed(title: str, items: Iterable[str]) -> list[str]:
    lines = [f"  {plain(item)}" for item in items]
    return ["", f"{title}:", *lines] if lines else []


def told(verdict: Verdict, advice: bool = False) -> str:
    lines = [f"{verdict.headline}."]
    for fault in verdict.faults:
        where = f" ({fault.place.file} line {fault.place.line})" if fault.place else ""
        lines += ["", plain_line(f"  {fault.summary}{where}")]
        lines += [plain_line(f"        {line}") for line in fault.detail.splitlines() if line.strip()][:6]
    lines += _listed("Missing", verdict.missing)
    for check in (*verdict.open, *verdict.accepted):
        lines += ["", *_check(check)]
    lines += _listed("Start-up scripts, which Pulli does not check", verdict.scripts)
    if advice:
        lines += _listed("Advice that never blocks", verdict.advice)
    if verdict.uncovered and not verdict.faults:
        many = len(verdict.uncovered)
        controls = "1 control" if many == 1 else f"{many} controls"
        lines += ["", f"Pulli does not check {controls} of the benchmark yet. The report names them."]
    return "\n".join(lines) + "\n"


def told_all(result: Result, advice: bool = False) -> str:
    assert result.verdict is not None
    lines = [told(result.verdict, advice).rstrip("\n")]
    lines += _listed("After the first draft", result.rounds)
    lines += _listed("For you to do", result.to_do)
    lines += _listed("Assumed", result.assumed)
    lines += _listed("Left out", result.left_out)
    lines += _listed("Added, but no check looks at it", result.unchecked)
    lines += _listed("Made up, so replace it before you apply", result.made_up)
    return "\n".join(lines) + "\n"
