from collections.abc import AsyncIterator
from typing import Any, Protocol

from pulli.shapes import Frozen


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
    options: dict[str, int | float]


class ModelUnavailable(Exception):
    pass


class PromptTooLong(Exception):
    pass


class Model(Protocol):
    async def info(self) -> ModelInfo: ...

    def stream(self, prompt: Prompt) -> AsyncIterator[str | Finished]: ...
