from datetime import datetime
from typing import Annotated, Literal

from pydantic import Field, TypeAdapter

from pulli.dots import Advice, Dot, DotResult
from pulli.intake import Given
from pulli.intent import Baseline, IntentSpec, Outside, Question
from pulli.recipe import Recipe
from pulli.repair_rule import Corrected, Judged, Problem, Reason
from pulli.shapes import Frozen, Options, types_of

Stage = Literal["understand", "retrieve", "generate", "screen", "validate", "check", "repair", "prove"]
Outcome = Literal["closed", "open", "invalid"]


class ModelUse(Frozen):
    model: str
    digest: str | None
    prompt: str
    options: Options
    prompt_tokens: int
    output_tokens: int
    seconds: float


class RunCreated(Frozen):
    type: Literal["run.created"] = "run.created"
    request: str
    benchmark: str
    parent: str | None = None
    intent: IntentSpec | None = None
    given: Given | None = None


class StageStarted(Frozen):
    type: Literal["stage.started"] = "stage.started"
    stage: Stage
    round: int


class StageFinished(Frozen):
    type: Literal["stage.finished"] = "stage.finished"
    stage: Stage
    round: int
    seconds: float


class IntentRead(Frozen):
    type: Literal["intent.read"] = "intent.read"
    intent: IntentSpec
    use: ModelUse | None = None


class IntentAsked(Frozen):
    type: Literal["intent.asked"] = "intent.asked"
    question: Question
    draft: IntentSpec
    use: ModelUse | None = None


class IntentAnswered(Frozen):
    type: Literal["intent.answered"] = "intent.answered"
    question: str
    choice: str


class IntentOutside(Frozen):
    type: Literal["intent.outside"] = "intent.outside"
    outside: Outside
    use: ModelUse | None = None


class Record(Frozen):
    control: str
    title: str
    number: str
    summary: str
    score: float


class ControlsFound(Frozen):
    type: Literal["controls.found"] = "controls.found"
    records: tuple[Record, ...]
    library: str
    dots: tuple[Dot, ...]
    baseline: Baseline | None = None
    recipe: Recipe | None = None


class DotsJoined(Frozen):
    type: Literal["dots.joined"] = "dots.joined"
    round: int
    dots: tuple[Dot, ...]
    reason: str


class CodeStarted(Frozen):
    type: Literal["code.started"] = "code.started"
    round: int
    adds: tuple[str, ...] = ()


class CodeDelta(Frozen):
    type: Literal["code.delta"] = "code.delta"
    round: int
    text: str


class CodeWritten(Frozen):
    type: Literal["code.written"] = "code.written"
    round: int
    code: str
    use: ModelUse


class CodeScreened(Frozen):
    type: Literal["code.screened"] = "code.screened"
    round: int
    problems: tuple[Problem, ...]


class ToolFinished(Frozen):
    type: Literal["tool.finished"] = "tool.finished"
    round: int
    step: str
    seconds: float


class CodeValidated(Frozen):
    type: Literal["code.validated"] = "code.validated"
    round: int
    code: str
    plan: str | None
    problems: tuple[Problem, ...]
    corrected: tuple[Corrected, ...] = ()


class CodeChecked(Frozen):
    type: Literal["code.checked"] = "code.checked"
    round: int
    judged: Judged
    newcomers: tuple[Dot, ...]
    newcomer_results: tuple[DotResult, ...]
    advice: tuple[Advice, ...]
    findings: str
    keys_from_outside: tuple[str, ...] = ()
    buckets_from_outside: tuple[str, ...] = ()
    scripts_unread: tuple[str, ...] = ()


class RoundSettled(Frozen):
    type: Literal["round.settled"] = "round.settled"
    round: int
    accepted: bool
    reasons: tuple[Reason, ...]
    given_up: tuple[str, ...] = ()


class NotAdded(Frozen):
    what: str
    why: str


class ProofBuilt(Frozen):
    type: Literal["proof.built"] = "proof.built"
    outcome: Outcome
    round: int
    bundle: str
    report: str
    left_out: tuple[NotAdded, ...] | None = None
    made_up: tuple[str, ...] | None = None


class RunFinished(Frozen):
    type: Literal["run.finished"] = "run.finished"
    outcome: Outcome


class RunFailed(Frozen):
    type: Literal["run.failed"] = "run.failed"
    message: str
    next_step: str


Payload = Annotated[
    RunCreated
    | StageStarted
    | StageFinished
    | IntentRead
    | IntentAsked
    | IntentAnswered
    | IntentOutside
    | ControlsFound
    | DotsJoined
    | CodeStarted
    | CodeDelta
    | CodeWritten
    | CodeScreened
    | ToolFinished
    | CodeValidated
    | CodeChecked
    | RoundSettled
    | ProofBuilt
    | RunFinished
    | RunFailed,
    Field(discriminator="type"),
]

TYPES = types_of(Payload)
payloads: TypeAdapter[Payload] = TypeAdapter(Payload)


class Event(Frozen):
    run: str
    seq: int
    at: datetime
    payload: Payload
