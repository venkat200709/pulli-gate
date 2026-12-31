import asyncio
import os
import sys
from collections.abc import Iterable
from datetime import UTC, date, datetime
from pathlib import Path

from pulli.actions import Result, Stopped, benchmark_of, check
from pulli.exports.sarif import sarif
from pulli.gate.comment import Links, notes_on, summary
from pulli.gate.repository import Entry, Repository, folder_of, reached, stacks_in
from pulli.gate.result import GateResult, Stack
from pulli.gate.rules import FILE, Rules, read_rules
from pulli.intake import NotReadable
from pulli.library import Library
from pulli.local import checking_tools
from pulli.names import new_id
from pulli.pipeline import Tools
from pulli.places import Place, within
from pulli.saying import plain
from pulli.settings import Settings
from pulli.verdict import Fault, Verdict

MOST = 20
AT_ONCE = 2
ANNOTATED = 40


async def _one(
    tools: Tools, repository: Repository, tree: dict[str, list[Entry]], folder: str, benchmark: str
) -> Result:
    try:
        return await check(tools, await repository.files(tree, folder), benchmark)
    except NotReadable as error:
        entries = tree[folder]
        meant = next((entry for entry in entries if entry.name in error.message), entries[0])
        place = Place(file=meant.name, line=1)
        fault = Fault(summary=error.message, detail=error.next_step, place=place)
        return Result(verdict=Verdict(run=new_id(), name="", benchmark=benchmark, checks=(), faults=(fault,)))


async def _rules(repository: Repository, commit: str, library: Library) -> Rules:
    entry = (await repository.tree(commit)).get(FILE)
    try:
        return read_rules(await repository.read(entry) if entry else None, library)
    except NotReadable as error:
        raise Stopped(f"{FILE}: {error.message}", error.next_step) from error


def _to_check(folders: Iterable[str], calls: dict[str, set[str]], rules: Rules, touched: set[str] | None) -> list[str]:
    behind = {folder: reached(calls, folder) for folder in folders if rules.covers(folder)}
    used = {home for folder, homes in behind.items() for home in homes if folder not in homes}
    return [
        folder
        for folder, homes in behind.items()
        if folder not in used and (touched is None or not touched.isdisjoint({folder, *homes}))
    ]


async def examine(
    tools: Tools, repository: Repository, base: str | None, today: date
) -> tuple[GateResult, dict[str, Result]]:
    head = await repository.commit("HEAD")
    before = await repository.commit(base) if base else head
    rules = await _rules(repository, before, tools.library)
    changed = await repository.changed(before, head) if base else set[str]()
    if FILE in changed:
        await _rules(repository, head, tools.library)
    benchmark = benchmark_of(tools.library, rules.benchmark)
    touched = {folder_of(path) for path in changed}
    folders = stacks_in(await repository.tree(head))
    stacks = _to_check(folders, await repository.calls(head, folders), rules, touched if base else None)
    if len(stacks) > MOST:
        said = f"{len(stacks)} stacks {'changed' if base else 'are here'}, and Pulli checks {MOST} at once"
        raise Stopped(said, "Split the change." if base else f"Name fewer of them under stacks in {FILE}.")
    places = asyncio.Semaphore(AT_ONCE)

    async def work(folder: str) -> Result:
        async with places:
            return await _one(tools, repository, folders, folder, benchmark)

    results = dict(zip(stacks, await asyncio.gather(*map(work, stacks)), strict=True))
    found = [
        Stack(folder=folder, verdict=rules.apply(folder, result.verdict, today).model_copy(update={"name": folder}))
        for folder, result in results.items()
        if result.verdict
    ]
    return GateResult(benchmark=benchmark, stacks=tuple(found), notes=notes_on(changed)), results


def _value(text: str) -> str:
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A").replace(":", "%3A").replace(",", "%2C")


def annotations(result: GateResult) -> list[str]:
    lines: list[str] = []
    for item in result.stacks:
        told = [
            *((fault.place, fault.summary, fault.detail) for fault in item.verdict.faults),
            *((check.place, check.title, check.when_open) for check in item.verdict.open),
        ]
        for place, title, text in told:
            where = f"file={_value(within(item.folder, place.file))},line={place.line}," if place else ""
            lines.append(f"::error {where}title={_value(plain(title))}::{_value(plain(text or title))}")
    return lines[:ANNOTATED]


def _keep(home: Path, tools: Tools, result: GateResult, results: dict[str, Result]) -> None:
    home.mkdir(parents=True, exist_ok=True)
    (home / "gate.json").write_text(result.model_dump_json(indent=2))
    verdicts = [
        ("" if item.folder == "." else item.folder, item.verdict, results[item.folder].code) for item in result.stacks
    ]
    (home / "pulli.sarif").write_bytes(sarif(tools.library, result.benchmark, verdicts))
    for item in results.values():
        if item.verdict and item.bundle:
            (home / f"evidence-{item.verdict.run}.zip").write_bytes(item.bundle)


def _links() -> Links | None:
    if repository := os.environ.get("GITHUB_REPOSITORY"):
        site = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
        return Links(repository=f"{site}/{repository}", commit=os.environ.get("GITHUB_SHA", "HEAD"))
    return None


async def gate(settings: Settings, home: Path, base: str | None, output: Path) -> bool:
    tools = checking_tools(settings)
    try:
        result, results = await examine(tools, Repository(home), base, datetime.now(UTC).date())
    except Stopped as error:
        result, results = GateResult(benchmark=tools.library.default_benchmark, trouble=error.message), {}
        result = result.model_copy(update={"next_step": error.next_step})
    _keep(output, tools, result, results)
    told = summary(tools.library, result, _links())
    (output / "summary.md").write_text(told)
    if os.environ.get("GITHUB_ACTIONS"):
        sys.stdout.write("".join(f"{line}\n" for line in annotations(result)))
    else:
        sys.stdout.write(told)
    return result.passes
