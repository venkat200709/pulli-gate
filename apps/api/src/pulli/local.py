import hashlib
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from pulli import events as ev
from pulli.assembly import sandbox
from pulli.library import Library
from pulli.models.base import Finished, ModelInfo, ModelUnavailable, Prompt
from pulli.pipeline import Pipeline, Tools
from pulli.seal import Kolam
from pulli.settings import Settings
from pulli.stages.retrieve import LIMIT, Index, Match
from pulli.state import RunState

Listen = Callable[[ev.Payload], Awaitable[None]]


async def unheard(_: ev.Payload) -> None:
    return None


class MemoryJournal:
    def __init__(self, run: str, listen: Listen = unheard) -> None:
        self.run = run
        self.listen = listen
        self._events: list[ev.Event] = []
        self._blobs: dict[str, bytes] = {}

    async def events(self) -> list[ev.Event]:
        return list(self._events)

    async def append(self, payload: ev.Payload) -> ev.Event:
        event = ev.Event(run=self.run, seq=len(self._events) + 1, at=datetime.now(UTC), payload=payload)
        self._events.append(event)
        await self.listen(payload)
        return event

    async def keep(self, body: bytes) -> str:
        digest = hashlib.sha256(body).hexdigest()
        self._blobs[digest] = body
        return digest

    async def fetch(self, digest: str) -> bytes:
        return self._blobs[digest]


class NoModel:
    async def info(self) -> ModelInfo:
        raise ModelUnavailable("Checking code does not use a model")

    async def stream(self, prompt: Prompt) -> AsyncIterator[str | Finished]:
        raise ModelUnavailable("Checking code does not use a model")
        yield ""


class EveryControl(Index):
    def __init__(self, library: Library) -> None:
        self.library = library

    def search(self, query: str, kind: str, benchmark: str, limit: int = LIMIT) -> list[Match]:
        return [Match(control=item.slug, score=0) for item in self.library.for_type(kind, benchmark)[:limit]]


def checking_tools(settings: Settings) -> Tools:
    library = Library(settings.controls_dir)
    return Tools(
        model=NoModel(),
        sandbox=sandbox(settings),
        library=library,
        index=EveryControl(library),
        kolam=Kolam(settings.kolam_dir),
        default_region=settings.default_region,
    )


@dataclass(frozen=True)
class Done:
    state: RunState
    report: bytes | None
    bundle: bytes | None

    @property
    def told(self) -> dict[str, Any] | None:
        return json.loads(self.report) if self.report else None


async def carry_on(tools: Tools, journal: MemoryJournal) -> Done:
    state = await Pipeline(tools, journal).run()
    proof = state.proof
    return Done(
        state=state,
        report=await journal.fetch(proof.report) if proof else None,
        bundle=await journal.fetch(proof.bundle) if proof else None,
    )
