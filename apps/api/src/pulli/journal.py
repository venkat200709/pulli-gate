from typing import Protocol

from pulli.events import Event, Payload


class Journal(Protocol):
    run: str

    async def events(self) -> list[Event]: ...

    async def append(self, payload: Payload) -> Event: ...

    async def keep(self, body: bytes) -> str: ...

    async def fetch(self, digest: str) -> bytes: ...
