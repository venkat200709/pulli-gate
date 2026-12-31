import asyncio
import json
import time
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from pulli import events as ev
from pulli import hcl, measures
from pulli.dots import fixed, newcomers
from pulli.intake import MAX_CHECKS, read
from pulli.intent import Outside
from pulli.jobs import missing_from_source
from pulli.journal import Journal
from pulli.library import Library
from pulli.models.base import Model, ModelUnavailable, PromptTooLong
from pulli.modules import in_one_place
from pulli.observed import observe
from pulli.plan import Plan, kind_of
from pulli.ranges import impossible
from pulli.recipe import Recipe
from pulli.repair_rule import Problem, reasons_not_to_add, reasons_to_reject
from pulli.sandbox import Sandbox, SandboxUnavailable, ToolFault
from pulli.screen import screen
from pulli.seal import Kolam
from pulli.stages.check import check
from pulli.stages.prove import bundle, left_out, made_up, outcome, report
from pulli.stages.retrieve import Index, retrieve
from pulli.stages.validate import Validated, tidy, validate
from pulli.state import RunState, Step, adding, apply, fold, next_step
from pulli.telemetry import span
from pulli.wishes import unmet

BATCH_SECONDS = 0.12


@dataclass(frozen=True)
class Tools:
    model: Model
    sandbox: Sandbox
    library: Library
    index: Index
    kolam: Kolam
    default_region: str
    recipe: Recipe | None = None


class Turn(TypedDict):
    state: RunState


class Pipeline:
    def __init__(self, tools: Tools, journal: Journal) -> None:
        self.tools = tools
        self.journal = journal
        self.state = RunState(id=journal.run)
        self._sent = 0.0
        self._pending = ""

    async def _add(self, payload: ev.Payload) -> None:
        await self.journal.append(payload)
        self.state = apply(self.state, payload)

    @asynccontextmanager
    async def _stage(self, stage: ev.Stage, number: int = 0) -> AsyncGenerator[None]:
        started = time.monotonic()
        await self._add(ev.StageStarted(stage=stage, round=number))
        try:
            with span(stage, **{"pulli.run": self.state.id, "pulli.round": number}):
                yield
        except Exception as error:
            measures.broken_stages.add(1, {"stage": stage, "error": type(error).__name__})
            raise
        seconds = time.monotonic() - started
        measures.stages.record(seconds, {"stage": stage})
        await self._add(ev.StageFinished(stage=stage, round=number, seconds=round(seconds, 2)))

    async def _tool(self, step: str, seconds: float) -> None:
        await self._add(ev.ToolFinished(round=self.state.last.number, step=step, seconds=seconds))

    async def understand(self) -> None:
        async with self._stage("understand"):
            choice = self.state.answers.get("exposure")
            if self.state.given:
                await self._add(ev.IntentRead(intent=read(self.state.given, self.tools.default_region)))
                return
            from pulli.stages.understand import answered, understand

            if choice and self.state.draft:
                await self._add(answered(self.state.draft, choice))
            else:
                await self._add(
                    await understand(
                        self.tools.model, self.tools.library, self.state.request, self.tools.default_region
                    )
                )

    async def retrieve(self) -> None:
        intent = self.state.intent
        assert intent is not None
        library, benchmark = self.tools.library, self.state.benchmark
        plan = await self._plan(self.state.last.plan) if intent.read_from_plan else None
        dots = fixed(library, benchmark, intent) if plan is None else newcomers(library, benchmark, plan, ())
        kinds = {kind_of(dot.resource) for dot in dots}
        about = self.state.request if plan is None else f"{self.state.request} {' '.join(sorted(kinds))}"
        async with self._stage("retrieve"):
            records = tuple(
                ev.Record(
                    control=match.control,
                    title=library.controls[match.control].title,
                    number=library.controls[match.control].numbers[benchmark],
                    summary=library.controls[match.control].summary,
                    score=match.score,
                )
                for match in retrieve(self.tools.index, about, intent, kinds, benchmark)
            )
            baseline = observe(plan) if plan else None
            await self._add(
                ev.ControlsFound(
                    records=records, library=library.version, dots=dots, baseline=baseline, recipe=self.tools.recipe
                )
            )
            if len(dots) > MAX_CHECKS:
                await self._add(ev.IntentOutside(outside=_too_large(len(dots))))

    async def _show(self, text: str) -> None:
        self._pending += text
        if self._pending and time.monotonic() - self._sent >= BATCH_SECONDS:
            await self._flush()

    async def _flush(self) -> None:
        if self._pending:
            piece, self._pending, self._sent = self._pending, "", time.monotonic()
            await self._add(ev.CodeDelta(round=self.state.last.number, text=piece))

    async def write(self) -> None:
        from pulli.stages.write import write

        rounds = self.state.rounds
        number = rounds[-1].number if rounds and rounds[-1].code is None else len(rounds)
        async with self._stage("repair" if number else "generate", number):
            adds = rounds[number].adds if number < len(rounds) else adding(self.state)
            await self._add(ev.CodeStarted(round=number, adds=adds))
            self._pending = ""
            code, use, problems = await write(self.tools.model, self.tools.library, self.state, self._show)
            await self._flush()
            await self._add(ev.CodeWritten(round=number, code=in_one_place(code), use=use))
            if problems:
                await self._add(ev.CodeScreened(round=number, problems=problems))

    async def screen(self) -> None:
        item = self.state.last
        assert item.code is not None
        async with self._stage("screen", item.number):
            problems = tuple(
                Problem(stage="screen", summary=refusal.message, line=refusal.line, block=refusal.block)
                for refusal in await asyncio.to_thread(screen, item.code, self.state.given is None)
            )
            await self._add(ev.CodeScreened(round=item.number, problems=problems))

    async def validate(self) -> None:
        item, intent = self.state.last, self.state.intent
        assert item.code is not None and intent is not None
        async with self._stage("validate", item.number):
            result = await self._validated(tidy(item.code), intent.region)
            plan = await self.journal.keep(_packed(result.plan)) if result.plan else None
            await self._add(
                ev.CodeValidated(
                    round=item.number,
                    code=result.code,
                    plan=plan,
                    problems=result.problems,
                    corrected=result.corrected,
                )
            )

    async def _validated(self, code: str, region: str) -> Validated:
        async def attempt(code: str) -> Validated:
            return await validate(self.tools.sandbox, region, code, self._tool)

        if self.state.given is not None:
            return await attempt(code)
        from pulli.stages.allowed import corrected

        tested = {block.address for block in hcl.blocks(self.state.standing.code or "")} if self.state.last.adds else ()
        return await corrected(self.tools.library.provider, code, tested, self.state.request, region, attempt)

    async def _plan(self, digest: str | None) -> Plan:
        assert digest is not None
        return json.loads(await self.journal.fetch(digest))

    async def check(self) -> None:
        item, intent = self.state.last, self.state.intent
        assert item.code is not None and item.plan is not None and intent is not None
        async with self._stage("check", item.number):
            plan = await self._plan(item.plan)
            result = await check(
                self.tools.sandbox,
                self.tools.library,
                self.state.benchmark,
                intent,
                self.state.dots or (),
                item.code,
                plan,
                self._tool,
                self.state.baseline,
            )
            kept = await self.journal.keep(_packed({"findings": result.findings, "tools": result.tools}))
            await self._add(
                ev.CodeChecked(
                    round=item.number,
                    judged=result.judged,
                    newcomers=result.newcomers,
                    newcomer_results=result.newcomer_results,
                    advice=result.advice,
                    findings=kept,
                    keys_from_outside=result.keys_from_outside,
                    buckets_from_outside=result.buckets_from_outside,
                    scripts_unread=result.scripts_unread,
                )
            )

    async def settle(self) -> None:
        item, before, intent = self.state.last, self.state.standing, self.state.intent
        assert intent is not None
        reasons = ()
        if item.number:
            unknown = missing_from_source(intent, before.code or "") if before.judged is None else ()
            reasons = reasons_to_reject(before.judged, unknown, item.judged, item.problems)
        given_up: tuple[str, ...] = ()
        if item.adds:
            added = bool(set(item.adds) - {wish.id for wish in unmet(intent, item.code or "")})
            reasons = reasons or reasons_not_to_add(item.newcomer_results, impossible(item.code or ""), added)
            from pulli.stages.extend import to_give_up

            given_up = to_give_up(self.tools.library, self.state, item, reasons)
        await self._add(ev.RoundSettled(round=item.number, accepted=not reasons, reasons=reasons, given_up=given_up))

    async def join(self) -> None:
        item = self.state.standing
        named = ", ".join(sorted({dot.resource for dot in item.newcomers}))
        source = "The first draft" if item.number == 0 else f"Round {item.number}"
        reason = f"{source} added {named}, so its checks count too."
        await self._add(ev.DotsJoined(round=item.number, dots=item.newcomers, reason=reason))

    async def prove(self) -> None:
        state, item = self.state, self.state.standing
        async with self._stage("prove", item.number):
            events = await self.journal.events()
            plan = await self.journal.fetch(item.plan) if item.plan else None
            kept = await self.journal.fetch(item.findings) if item.findings else None
            told = report(self.tools.library, state, events, json.loads(kept)["tools"] if kept else {})
            body = bundle(self.tools.kolam, state, told, events, plan, kept)
            await self._add(
                ev.ProofBuilt(
                    outcome=outcome(state),
                    round=item.number,
                    bundle=await self.journal.keep(body),
                    report=await self.journal.keep(_packed(told)),
                    left_out=left_out(state),
                    made_up=made_up(state),
                )
            )

    async def finish(self) -> None:
        assert self.state.proof is not None
        await self._add(ev.RunFinished(outcome=self.state.proof.outcome))

    def _graph(self) -> Any:
        steps = {
            "understand": self.understand,
            "retrieve": self.retrieve,
            "write": self.write,
            "screen": self.screen,
            "validate": self.validate,
            "check": self.check,
            "settle": self.settle,
            "join": self.join,
            "prove": self.prove,
            "finish": self.finish,
        }
        targets: dict[str, str] = {**{name: name for name in steps}, "pause": END}

        def node(work: Any) -> Any:
            async def run(_: Turn) -> Turn:
                await work()
                return {"state": self.state}

            return run

        def route(turn: Turn) -> Step:
            return next_step(turn["state"])

        graph: Any = StateGraph(Turn)
        for name, work in steps.items():
            graph.add_node(name, node(work))
            graph.add_conditional_edges(name, route, targets)
        graph.add_conditional_edges(START, route, targets)
        return graph.compile()

    async def run(self) -> RunState:
        self.state = fold(self.journal.run, [event.payload for event in await self.journal.events()])
        try:
            await self._graph().ainvoke({"state": self.state}, {"recursion_limit": 100})
        except ModelUnavailable as error:
            await self._add(ev.RunFailed(message=str(error), next_step=error.next_step))
        except PromptTooLong:
            await self._add(
                ev.RunFailed(
                    message="This does not fit the model",
                    next_step="Check fewer files at once." if self.state.given else "Ask for fewer things at once.",
                )
            )
        except ToolFault as error:
            await self._add(
                ev.RunFailed(
                    message=str(error),
                    next_step="The fault is in Pulli, not in the code. Continue to try again, or change the request.",
                )
            )
        except SandboxUnavailable as error:
            await self._add(ev.RunFailed(message=str(error), next_step="Check that Docker is running, then continue."))
        return self.state


def _too_large(count: int) -> Outside:
    message = f"This code gets {count} checks, and Pulli draws at most {MAX_CHECKS}. Check it in smaller parts."
    return Outside(needs=(), message=message)


def _packed(value: Any) -> bytes:
    return json.dumps(value, separators=(",", ":"), sort_keys=True).encode()
