import re
from collections.abc import Iterable, Sequence

from pydantic import Field

from pulli import events as ev
from pulli.intake import File, named, take_in
from pulli.intent import Question
from pulli.library import Library
from pulli.local import Listen, MemoryJournal, carry_on, unheard
from pulli.mend import NotMended, mended
from pulli.names import new_id
from pulli.pipeline import Tools
from pulli.shapes import Frozen
from pulli.stages.prove import files_of, made_up, without_a_check
from pulli.state import RunState
from pulli.verdict import Verdict, verdict
from pulli.wishes import unmet

EXAMPLES = re.compile(r"203\.0\.113\.0/24|2001:db8::/32", re.IGNORECASE)


class Stopped(Exception):
    def __init__(self, message: str, next_step: str) -> None:
        super().__init__(message)
        self.message = message.rstrip(".")
        self.next_step = next_step


class Result(Frozen):
    verdict: Verdict | None = None
    question: Question | None = None
    files: dict[str, str] = Field(default_factory=dict[str, str])
    rounds: tuple[str, ...] = ()
    assumed: tuple[str, ...] = ()
    left_out: tuple[str, ...] = ()
    unchecked: tuple[str, ...] = ()
    made_up: tuple[str, ...] = ()
    to_do: tuple[str, ...] = ()
    code: dict[str, str] = Field(default_factory=dict[str, str])
    bundle: bytes | None = None


def benchmark_of(library: Library, wanted: str | None) -> str:
    if not wanted:
        return library.default_benchmark
    for name in library.benchmarks:
        if wanted.removeprefix("v") in {name, name.removeprefix("cis-aws-")}:
            return name
    known = " or ".join(name.removeprefix("cis-aws-") for name in library.benchmarks)
    raise Stopped(f"Pulli does not know version {wanted[:40]} of the benchmark", f"Use {known}.")


def rounds_of(state: RunState) -> tuple[str, ...]:
    said: list[str] = []
    for item in state.rounds[1:]:
        if item.adds and item.accepted:
            left_over = {wish.id for wish in unmet(state.intent, item.code or "")}
            said.append(f"Round {item.number} added {', '.join(name for name in item.adds if name not in left_over)}")
        elif item.accepted:
            left = len(item.judged.open_dots) if item.judged else 0
            said.append(f"Round {item.number} was accepted, {left} open")
        else:
            said.append(f"Round {item.number} was rejected: {'; '.join(reason.message for reason in item.reasons)}")
    return tuple(said)


def _to_do(before: Iterable[str], after: Iterable[str]) -> tuple[str, ...]:
    known, found = (set(EXAMPLES.findall(" ".join(texts))) for texts in (before, after))
    return tuple(
        f"{item} is an example address that nobody has. Put in the range that may really connect, or remove the rule"
        for item in sorted(found - known)
    )


async def _finish(tools: Tools, journal: MemoryJournal, files: Sequence[File] | None = None) -> tuple[RunState, Result]:
    done = await carry_on(tools, journal)
    state = done.state
    if state.failed:
        raise Stopped(state.failed.message, state.failed.next_step)
    if state.question:
        return state, Result(question=state.question)
    if files is None and state.outside:
        raise Stopped(state.outside.message, "Ask for the parts that Pulli can build, or split the request.")
    changed = _written(state, files)
    given = [*(file for file in files or () if file.name not in changed)]
    given += [File(name=name, text=text) for name, text in changed.items()]
    intent = state.intent
    return state, Result(
        verdict=verdict(tools.library, state, done.told, given, await journal.events()),
        files=changed,
        rounds=rounds_of(state),
        assumed=tuple(item.because for item in intent.assumptions) if intent and files is None else (),
        left_out=tuple(f"{item.what}. {item.why}" for item in (state.proof.left_out or () if state.proof else ())),
        unchecked=without_a_check(state),
        made_up=made_up(state),
        to_do=_to_do((file.text for file in files or ()), changed.values()),
        code={file.name: file.text for file in sorted(given, key=lambda file: file.name)},
        bundle=done.bundle,
    )


def _written(state: RunState, files: Sequence[File] | None) -> dict[str, str]:
    if files is None:
        return files_of(state)
    if state.given is None or state.outside or not state.standing.number:
        return {}
    try:
        return mended(files, state.given.code, state.standing.code or "")
    except NotMended as error:
        raise Stopped(str(error), "Take the secret out of the code first.") from error


async def _submit(tools: Tools, files: Sequence[File], repair: bool, benchmark: str | None, listen: Listen) -> Result:
    given = take_in(files, repair)
    journal = MemoryJournal(new_id(), listen)
    created = ev.RunCreated(request=named(given), benchmark=benchmark_of(tools.library, benchmark), given=given)
    await journal.append(created)
    return (await _finish(tools, journal, files))[1]


async def check(tools: Tools, files: Sequence[File], benchmark: str | None = None, listen: Listen = unheard) -> Result:
    return await _submit(tools, files, False, benchmark, listen)


async def fix(tools: Tools, files: Sequence[File], benchmark: str | None = None, listen: Listen = unheard) -> Result:
    return await _submit(tools, files, True, benchmark, listen)


async def gen(
    tools: Tools,
    request: str,
    benchmark: str | None = None,
    answer: str | None = None,
    listen: Listen = unheard,
) -> Result:
    journal = MemoryJournal(new_id(), listen)
    await journal.append(ev.RunCreated(request=request, benchmark=benchmark_of(tools.library, benchmark)))
    state, result = await _finish(tools, journal)
    while state.question and answer:
        if answer not in {choice.id for choice in state.question.choices}:
            known = ", ".join(choice.id for choice in state.question.choices)
            raise Stopped(f"{answer[:40]} is not one of the answers", f"Use one of these: {known}.")
        await journal.append(ev.IntentAnswered(question=state.question.id, choice=answer))
        state, result = await _finish(tools, journal)
    return result
