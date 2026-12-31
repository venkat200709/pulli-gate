from typing import Any, get_args

from pydantic import BaseModel, ConfigDict


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


def types_of(union: Any) -> frozenset[str]:
    return frozenset(kind.model_fields["type"].default for kind in get_args(get_args(union)[0]))


Options = dict[str, int | float | str]
