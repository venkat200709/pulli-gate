from collections.abc import AsyncIterator
from typing import Any, Protocol

from pulli.shapes import Frozen, Options


class Prompt(Frozen):
    name: str
    version: str
    system: str
    user: str
    answer: dict[str, Any] | None = None


class Finished(Frozen):
    text: str
    cut_off: bool
    prompt_tokens: int
    output_tokens: int
    seconds: float


class ModelInfo(Frozen):
    name: str
    digest: str | None
    options: Options


class ModelUnavailable(Exception):
    next_step = "Check that the model is running, then continue."


class ModelBusy(ModelUnavailable):
    next_step = "Wait a few minutes, then continue. What is finished stays."

    def __init__(self, seconds: float) -> None:
        super().__init__("The model host takes no more work right now")
        self.seconds = seconds


class PromptTooLong(Exception):
    pass


class Model(Protocol):
    async def info(self) -> ModelInfo: ...

    def stream(self, prompt: Prompt) -> AsyncIterator[str | Finished]: ...
