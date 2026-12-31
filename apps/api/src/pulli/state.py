from collections.abc import Iterable
from typing import Literal

from pydantic import BaseModel

from pulli import events as ev
from pulli.dots import Dot, DotResult
from pulli.intake import Given
from pulli.intent import Baseline, IntentSpec, Outside, Question
from pulli.recipe import Recipe
from pulli.repair_rule import Corrected, Judged, Problem, Reason
from pulli.wishes import unmet

ROUNDS, ADDITIONS = 3, 4

Step = Literal[
    "understand", "retrieve", "write", "screen", "validate", "check", "settle", "join", "prove", "finish", "pause"
]


class Round(BaseModel):
    number: int
    code: str | None = None
    screened: bool = False
    validated: bool = False
    plan: str | None = None
    findings: str | None = None
    problems: tuple[Problem, ...] = ()
    corrected: tuple[Corrected, ...] = ()
    judged: Judged | None = None
    newcomers: tuple[Dot, ...] = ()
    newcomer_results: tuple[DotResult, ...] = ()
    keys_from_outside: tuple[str, ...] = ()
    buckets_from_outside: tuple[str, ...] = ()
    scripts_unread: tuple[str, ...] = ()
    accepted: bool | None = None
    reasons: tuple[Reason, ...] = ()
    adds: tuple[str, ...] = ()
    given_up: tuple[str, ...] = ()

    @property
    def refused(self) -> bool:
        return any(problem.stage == "screen" for problem in self.problems)


class RunState(BaseModel):
    id: str
    request: str = ""
    benchmark: str = ""
    intent: IntentSpec | None = None
    given: Given | None = None
    baseline: Baseline | None = None
    question: Question | None = None
    draft: IntentSpec | None = None
    answers: dict[str, str] = {}
    outside: Outside | None = None
    records: tuple[ev.Record, ...] = ()
    dots: tuple[Dot, ...] | None = None
    recipe: Recipe | None = None
    rounds: list[Round] = []
    current: int = 0
    given_up: tuple[str, ...] = ()
    proof: ev.ProofBuilt | None = None
    outcome: ev.Outcome | None = None
    failed: ev.RunFailed | None = None

    @property
    def last(self) -> Round:
        return self.rounds[-1]

    @property
    def standing(self) -> Round:
        return self.rounds[self.current]


def _round(state: RunState, number: int) -> Round:
    return state.rounds[number]


def apply(state: RunState, payload: ev.Payload) -> RunState:
    state = state.model_copy(update={"rounds": [item.model_copy() for item in state.rounds], "failed": None})
    match payload:
        case ev.RunCreated():
            state.request, state.benchmark, state.intent = payload.request, payload.benchmark, payload.intent
            if payload.given:
                state.given, state.rounds = payload.given, [Round(number=0, code=payload.given.code)]
        case ev.IntentRead():
            state.intent, state.question = payload.intent, None
        case ev.IntentAsked():
            state.question, state.draft = payload.question, payload.draft
        case ev.IntentAnswered():
            state.answers = {**state.answers, payload.question: payload.choice}
            state.question = None
        case ev.IntentOutside():
            state.outside = payload.outside
        case ev.ControlsFound():
            state.records, state.dots, state.baseline = payload.records, payload.dots, payload.baseline
            state.recipe = payload.recipe
        case ev.CodeStarted():
            if payload.round == len(state.rounds):
                state.rounds.append(Round(number=payload.round, adds=payload.adds))
        case ev.CodeWritten():
            _round(state, payload.round).code = payload.code
        case ev.CodeScreened():
            item = _round(state, payload.round)
            item.screened, item.problems = True, payload.problems
        case ev.CodeValidated():
            item = _round(state, payload.round)
            item.validated, item.code = True, payload.code
            item.plan, item.problems = payload.plan, payload.problems
            item.corrected = payload.corrected
        case ev.CodeChecked():
            item = _round(state, payload.round)
            item.judged, item.findings = payload.judged, payload.findings
            item.newcomers, item.newcomer_results = payload.newcomers, payload.newcomer_results
            item.keys_from_outside = payload.keys_from_outside
            item.buckets_from_outside = payload.buckets_from_outside
            item.scripts_unread = payload.scripts_unread
        case ev.RoundSettled():
            item = _round(state, payload.round)
            item.accepted, item.reasons = payload.accepted, payload.reasons
            item.given_up = payload.given_up
            state.given_up = (*state.given_up, *payload.given_up)
            if payload.accepted:
                state.current = payload.round
        case ev.DotsJoined():
            item = _round(state, payload.round)
            state.dots = (*(state.dots or ()), *payload.dots)
            if item.judged:
                item.judged = item.judged.model_copy(update={"dots": (*item.judged.dots, *item.newcomer_results)})
            item.newcomers, item.newcomer_results = (), ()
        case ev.ProofBuilt():
            state.proof = payload
        case ev.RunFinished():
            state.outcome = payload.outcome
        case ev.RunFailed():
            state.failed = payload
        case _:
            pass
    return state


def fold(run: str, payloads: Iterable[ev.Payload]) -> RunState:
    state = RunState(id=run)
    for payload in payloads:
        state = apply(state, payload)
    return state


def _closed(state: RunState) -> bool:
    judged = state.standing.judged
    return judged is not None and judged.closed


def adding(state: RunState) -> tuple[str, ...]:
    if not state.rounds or not _closed(state) or sum(1 for item in state.rounds if item.adds) >= ADDITIONS:
        return ()
    return tuple(wish.id for wish in unmet(state.intent, state.standing.code or "", state.given_up))


def _repairs_left(state: RunState) -> bool:
    return not _closed(state) and sum(1 for item in state.rounds[1:] if not item.adds) < ROUNDS


def _within_round(item: Round, dots_known: bool) -> Step | None:
    if item.code is None:
        return "write"
    if not item.screened:
        return "screen"
    if not item.problems and not item.validated:
        return "validate"
    if not item.problems and item.judged is None:
        return "check" if dots_known else "retrieve"
    return "settle" if item.accepted is None else None


def next_step(state: RunState) -> Step:
    if state.outcome or state.outside or state.question:
        return "pause"
    if state.intent is None:
        return "understand"
    if state.dots is None and not state.intent.read_from_plan:
        return "retrieve"
    if not state.rounds:
        return "write"
    if step := _within_round(state.last, state.dots is not None):
        return step
    if state.standing.newcomers:
        return "join"
    if state.proof:
        return "finish"
    left_alone = state.given and (not state.given.repair or state.rounds[0].refused)
    return "write" if not left_alone and (adding(state) or _repairs_left(state)) else "prove"
