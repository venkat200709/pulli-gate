import asyncio
import json
import uuid
from collections.abc import Awaitable, Callable
from typing import Any, Literal, Protocol

Mode = Literal["validate", "judge", "tools"]
KILLED = 137
OnStep = Callable[[str, float], Awaitable[None]]

BOX = (
    *("--rm", "--init", "--read-only"),
    *("--user", "10001:10001", "--cap-drop", "ALL", "--security-opt", "no-new-privileges"),
    *("--cpus", "2", "--memory", "2g", "--memory-swap", "2g", "--pids-limit", "256"),
    *("--tmpfs", "/work:rw,noexec,nosuid,size=256m,uid=10001,gid=10001"),
    *("--tmpfs", "/tmp:rw,noexec,nosuid,size=64m"),
)
LIMITS = ("--interactive", "--network", "none", *BOX)


class SandboxUnavailable(Exception):
    pass


class ToolFault(Exception):
    pass


class SandboxTimeout(Exception):
    pass


class Sandbox(Protocol):
    async def run(self, mode: Mode, given: dict[str, Any], on_step: OnStep) -> dict[str, Any]: ...


class Toolbox(Sandbox, Protocol):
    async def tools(self) -> dict[str, str]: ...


async def docker(*args: str, given: bytes | None = None, seconds: float = 30) -> tuple[int, str, str]:
    pipe = asyncio.subprocess.PIPE
    try:
        process = await asyncio.create_subprocess_exec("docker", *args, stdin=pipe, stdout=pipe, stderr=pipe)
    except FileNotFoundError as error:
        raise SandboxUnavailable("Docker is not installed") from error
    try:
        async with asyncio.timeout(seconds):
            said, error = await process.communicate(given)
    except TimeoutError as error:
        raise SandboxUnavailable("Docker is not answering") from error
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
    return process.returncode or 0, said.decode(errors="replace"), error.decode(errors="replace")


async def quiet(step: str, seconds: float) -> None:
    return None


class DockerSandbox:
    def __init__(self, image: str, seconds: int, prefix: str = "pulli") -> None:
        self.image = image
        self.seconds = seconds
        self.prefix = prefix
        self._tools: tuple[str, dict[str, str]] = ("", {})

    async def tools(self) -> dict[str, str]:
        code, image, error = await docker("image", "inspect", "--format", "{{.Id}}", self.image)
        if code:
            missing = "no such image" in error.lower()
            raise SandboxUnavailable(f"Build {self.image} first" if missing else "Docker is not answering")
        if self._tools[0] != image:
            self._tools = (image, (await self.run("tools", {}, quiet))["tools"])
        return self._tools[1]

    async def _drain(self, stream: asyncio.StreamReader, on_step: OnStep) -> str:
        said = ""
        async for line in stream:
            text = line.decode(errors="replace")
            if text.startswith('{"step"'):
                step = json.loads(text)
                await on_step(step["step"], step["seconds"])
            else:
                said = (said + text)[-2000:]
        return said

    async def run(self, mode: Mode, given: dict[str, Any], on_step: OnStep) -> dict[str, Any]:
        name = f"{self.prefix}-{uuid.uuid4().hex[:12]}"
        pipe = asyncio.subprocess.PIPE
        try:
            process = await asyncio.create_subprocess_exec(
                "docker",
                "run",
                "--name",
                name,
                *LIMITS,
                "--env",
                f"PULLI_SECONDS={self.seconds + 5}",
                self.image,
                mode,
                stdin=pipe,
                stdout=pipe,
                stderr=pipe,
                limit=1 << 20,
            )
        except FileNotFoundError as error:
            raise SandboxUnavailable("Docker is not installed") from error
        assert process.stdin and process.stdout and process.stderr
        try:
            async with asyncio.timeout(self.seconds):
                process.stdin.write(json.dumps(given).encode())
                process.stdin.write_eof()
                said, output = await asyncio.gather(self._drain(process.stderr, on_step), process.stdout.read())
                await process.wait()
        except TimeoutError as error:
            raise SandboxTimeout(f"The tools were stopped after {self.seconds} seconds") from error
        finally:
            if process.returncode is None:
                await self._kill(name)
                await process.wait()
        if process.returncode == KILLED:
            raise SandboxTimeout("The tools were stopped, because the code needed more memory than they may use")
        if not output:
            raise SandboxUnavailable(said.strip() or f"The sandbox ended with code {process.returncode}")
        return json.loads(output)

    async def _kill(self, name: str) -> None:
        null = asyncio.subprocess.DEVNULL
        killer = await asyncio.create_subprocess_exec("docker", "kill", name, stdout=null, stderr=null)
        await killer.wait()
