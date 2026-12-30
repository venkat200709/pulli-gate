import base64
import json
import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import httpx
from pydantic import ValidationError

from pulli.actions import Stopped
from pulli.gate.comment import MARK, Links, body, notes_on
from pulli.gate.result import GateResult
from pulli.library import Library
from pulli.seal import Kolam, seal

log = logging.getLogger("pulli.gate")

BOT = "github-actions[bot]"
BRANCH = "pulli-seals"
ABOUT = "# Seals\n\nEach picture is the kolam of one check on a pull request. Pulli writes this branch.\n"
MAX_RESULT = 5_000_000
PAGES = 10
FILE_PAGES = 30
TRIES = 4


@dataclass(frozen=True)
class Asked:
    pull: int
    commit: str
    run: str
    succeeded: bool


@dataclass
class GitHub:
    client: httpx.AsyncClient
    repository: str

    async def call(self, method: str, path: str, ok: tuple[int, ...] = (200, 201), **given: Any) -> Any:
        try:
            response = await self.client.request(method, f"/repos/{self.repository}/{path}", **given)
        except httpx.HTTPError as error:
            raise Stopped("GitHub did not answer", "Run this job again.") from error
        if response.status_code not in ok:
            raise Refused(response.status_code, f"GitHub answered {response.status_code} to {method} {path}")
        return response.json() if response.content else None


class Refused(Stopped):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message, "Look at the permissions of this workflow in docs/gate.md.")
        self.status = status


async def pull_of(github: GitHub, run: Mapping[str, Any]) -> Asked | None:
    if run["event"] != "pull_request" or not run.get("head_repository"):
        return None
    owner, branch = run["head_repository"]["owner"]["login"], run["head_branch"]
    found = await github.call("GET", "pulls", params={"state": "open", "head": f"{owner}:{branch}", "per_page": 20})
    for item in found:
        if item["head"]["sha"] == run["head_sha"]:
            return Asked(
                pull=item["number"],
                commit=run["head_sha"],
                run=run["html_url"],
                succeeded=run["conclusion"] == "success",
            )
    return None


def result_in(home: Path, library: Library, succeeded: bool) -> GateResult:
    nothing = GateResult(benchmark=library.default_benchmark, trouble="The check ended before it had a result")
    path = home / "gate.json"
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_RESULT:
        return nothing
    try:
        found = GateResult.model_validate(json.loads(path.read_bytes()))
    except (ValidationError, ValueError, RecursionError):
        return nothing
    controls = [check.control for item in found.stacks for check in item.verdict.checks]
    if found.benchmark not in library.benchmarks or not set(controls) <= set(library.controls):
        return nothing
    if found.passes and not succeeded:
        return nothing
    return found


async def _noted(github: GitHub, pull: int, result: GateResult) -> GateResult:
    changed: set[str] = set()
    for page in range(1, FILE_PAGES + 1):
        found = await github.call("GET", f"pulls/{pull}/files", params={"per_page": 100, "page": page})
        changed |= {str(item.get(key) or "") for item in found for key in ("filename", "previous_filename")}
        if len(found) < 100:
            break
    return result.model_copy(update={"notes": tuple(dict.fromkeys((*result.notes, *notes_on(changed))))})


async def _branch(github: GitHub) -> None:
    try:
        await github.call("GET", f"git/ref/heads/{BRANCH}")
        return
    except Refused as error:
        if error.status != 404:
            raise
    tree = {"tree": [{"path": "README.md", "mode": "100644", "type": "blob", "content": ABOUT}]}
    made = await github.call("POST", "git/trees", json=tree)
    commit = await github.call("POST", "git/commits", json={"message": "Start the seals", "tree": made["sha"]})
    try:
        await github.call("POST", "git/refs", json={"ref": f"refs/heads/{BRANCH}", "sha": commit["sha"]})
    except Refused as error:
        if error.status != 422:
            raise


async def _picture(github: GitHub, name: str, drawn: str, pull: int) -> None:
    given = {
        "message": f"Seal of a check on pull request {pull}",
        "content": base64.b64encode(drawn.encode()).decode(),
        "branch": BRANCH,
    }
    for left in reversed(range(TRIES)):
        try:
            await github.call("PUT", f"contents/{name}", json=given)
            return
        except Refused as error:
            if error.status != 409 or not left:
                raise


async def seals(github: GitHub, kolam: Kolam, result: GateResult, asked: Asked, site: str) -> dict[str, str]:
    found: dict[str, str] = {}
    try:
        await _branch(github)
        for item in result.stacks:
            if item.verdict.checks:
                states = [check.state for check in item.verdict.checks]
                name = f"{item.verdict.run}.svg"
                await _picture(github, name, seal(kolam, item.verdict.run, states, item.verdict.headline), asked.pull)
                found[item.verdict.run] = f"{site}/{github.repository}/raw/{BRANCH}/{name}"
    except Refused as error:
        log.warning("the seals could not be kept", extra={"fields": {"status": error.status}})
    return found


async def _earlier(github: GitHub, pull: int) -> int | None:
    for page in range(1, PAGES + 1):
        found = await github.call("GET", f"issues/{pull}/comments", params={"per_page": 100, "page": page})
        for item in found:
            if (item.get("user") or {}).get("login") == BOT and (item.get("body") or "").startswith(MARK):
                return item["id"]
        if len(found) < 100:
            return None
    return None


async def comment(github: GitHub, library: Library, result: GateResult, asked: Asked, links: Links) -> str | None:
    earlier = await _earlier(github, asked.pull)
    if earlier is None and not result.stacks and not result.trouble and not result.notes:
        return None
    text = {"body": body(library, result, links)}
    if earlier:
        return (await github.call("PATCH", f"issues/comments/{earlier}", json=text))["html_url"]
    return (await github.call("POST", f"issues/{asked.pull}/comments", json=text))["html_url"]


def _outputs(**given: str) -> None:
    if path := os.environ.get("GITHUB_OUTPUT"):
        with Path(path).open("a") as out:
            out.writelines(f"{name}={value}\n" for name, value in given.items())


async def answer(
    library: Library,
    kolam: Kolam,
    home: Path,
    event: Mapping[str, Any],
    transport: httpx.AsyncBaseTransport | None = None,
) -> str:
    run, repository = event["workflow_run"], os.environ["GITHUB_REPOSITORY"]
    site = os.environ.get("GITHUB_SERVER_URL", "https://github.com")
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    api = os.environ.get("GITHUB_API_URL", "https://api.github.com")
    async with httpx.AsyncClient(base_url=api, headers=headers, timeout=30, transport=transport) as client:
        github = GitHub(client, repository)
        if run["event"] == "push" and run["head_branch"] == event["repository"]["default_branch"]:
            _outputs(ref=f"refs/heads/{run['head_branch']}", commit=run["head_sha"])
            return "This was a push, so there is no pull request to answer"
        asked = await pull_of(github, run)
        if asked is None:
            return "No open pull request ends with this commit, so there is nothing to answer"
        _outputs(ref=f"refs/pull/{asked.pull}/head", commit=asked.commit)
        result = await _noted(github, asked.pull, result_in(home, library, asked.succeeded))
        links = Links(repository=f"{site}/{repository}", commit=asked.commit, run=asked.run)
        if result.stacks:
            links = replace(links, seals=await seals(github, kolam, result, asked, site))
        posted = await comment(github, library, result, asked, links)
        return f"Answered in {posted}" if posted else "No Terraform changed, so there is nothing to say"
