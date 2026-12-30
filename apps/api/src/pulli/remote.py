import json
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any

import httpx

from pulli.sandbox import Mode, OnStep, SandboxTimeout, SandboxUnavailable


class RemoteSandbox:
    def __init__(self, socket: str, seconds: int) -> None:
        self.socket = socket
        self.seconds = seconds

    @asynccontextmanager
    async def _client(self) -> AsyncGenerator[httpx.AsyncClient]:
        transport = httpx.AsyncHTTPTransport(uds=self.socket)
        timeout = httpx.Timeout(10, read=self.seconds + 30)
        async with httpx.AsyncClient(transport=transport, base_url="http://runner", timeout=timeout) as client:
            yield client

    async def tools(self) -> dict[str, str]:
        try:
            async with self._client() as client:
                response = await client.get("/tools")
        except httpx.HTTPError as error:
            raise SandboxUnavailable("The sandbox runner is not answering") from error
        said = response.json()
        if response.status_code != 200:
            raise SandboxUnavailable(said["message"])
        return said

    async def run(self, mode: Mode, given: dict[str, Any], on_step: OnStep) -> dict[str, Any]:
        try:
            async with self._client() as client, client.stream("POST", f"/run/{mode}", json=given) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    item = json.loads(line)
                    if "step" in item:
                        await on_step(item["step"], item["seconds"])
                    elif "timeout" in item:
                        raise SandboxTimeout(item["timeout"])
                    elif "unavailable" in item:
                        raise SandboxUnavailable(item["unavailable"])
                    else:
                        return item["result"]
        except httpx.HTTPError as error:
            raise SandboxUnavailable("The sandbox runner is not answering") from error
        raise SandboxUnavailable("The sandbox runner closed the connection before it finished")
