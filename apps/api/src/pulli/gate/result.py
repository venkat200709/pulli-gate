from typing import Literal

from pydantic import Field

from pulli.shapes import Frozen
from pulli.verdict import Verdict

Note = Literal["rules_changed", "workflow_changed"]


class Stack(Frozen):
    folder: str = Field(max_length=1000)
    verdict: Verdict


class GateResult(Frozen):
    benchmark: str
    stacks: tuple[Stack, ...] = Field(default=(), max_length=20)
    notes: tuple[Note, ...] = ()
    trouble: str | None = Field(default=None, max_length=1000)
    next_step: str = Field(default="", max_length=1000)

    @property
    def passes(self) -> bool:
        return self.trouble is None and all(item.verdict.passes for item in self.stacks)

    @property
    def counted(self) -> tuple[int, int, int]:
        checks = [check for item in self.stacks for check in item.verdict.checks]
        return (
            len(checks),
            len([check for check in checks if check.state == "open"]),
            len([check for check in checks if check.state == "excepted"]),
        )
