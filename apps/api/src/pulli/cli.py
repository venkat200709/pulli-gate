import argparse
import asyncio
import difflib
import importlib.util
import io
import json
import sys
from collections.abc import Awaitable, Callable, Sequence
from pathlib import Path

CLOSED, OPEN, NOT_CHECKED, QUESTION = 0, 1, 2, 3
WRITING = {"fix", "gen", "mcp"}
FORMATS = ("text", "json", "sarif", "pdf", "zip")
BY_NAME = {".json": "json", ".sarif": "sarif", ".pdf": "pdf", ".zip": "zip"}
STAGES = {
    "generate": "Writing. This can take minutes without a graphics card",
    "repair": "Repairing what is open, round {round}. This can take minutes without a graphics card",
    "validate": "Planning with Terraform",
    "check": "Checking with Checkov and Pulli's own rules",
}


def _arguments() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pulli",
        description="Writes, checks and repairs Terraform for AWS against the CIS benchmark.",
        epilog="It ends with 0 when every check holds, 1 when one is open, 2 when nothing could be checked, "
        "and 3 when it needs an answer.",
    )
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")

    check = commands.add_parser("check", help="check the Terraform in a folder")
    fix = commands.add_parser("fix", help="check it, and repair what is open in the files")
    gen = commands.add_parser("gen", help="write Terraform for a request in plain English")
    gate = commands.add_parser("gate", help="check the stacks that a pull request changes")
    commands.add_parser("mcp", help="offer gen, check and fix to an assistant, over standard input and output")

    for command in (check, fix):
        command.add_argument("folder", nargs="?", type=Path, default=Path())
    fix.add_argument("--show", action="store_true", help="show the changes and write nothing")
    gen.add_argument("request")
    gen.add_argument("--to", type=Path, required=True, metavar="FOLDER", help="the folder to write to")
    gen.add_argument("--answer", metavar="CHOICE", help="the answer, when Pulli asks a question")
    for command in (check, fix, gen):
        command.add_argument("--benchmark", metavar="VERSION", help="7.1.0 or 5.0.0")
        command.add_argument("--format", choices=FORMATS, help="what to print, or what --output holds")
        command.add_argument("--output", type=Path, metavar="FILE", help="write the result to a file")
        command.add_argument("--advice", action="store_true", help="also list advice that never blocks")

    comment = commands.add_parser("comment", help="answer a pull request with the result, inside a GitHub workflow")
    comment.add_argument("results", type=Path, help="the folder that gate wrote")
    comment.add_argument("--event", type=Path, required=True, help="the event that started the workflow")

    gate.add_argument("--base", metavar="COMMIT", help="check what changed since then. Without it, every stack")
    gate.add_argument("--repository", type=Path, default=Path(), metavar="FOLDER")
    gate.add_argument("--output", type=Path, required=True, metavar="FOLDER", help="where the results go")
    return parser


def _say(text: str) -> None:
    sys.stderr.write(f"{text}\n")
    sys.stderr.flush()


async def _progress(payload: object) -> None:
    from pulli.events import StageStarted

    if isinstance(payload, StageStarted) and (said := STAGES.get(payload.stage)):
        _say(said.format(round=payload.round))


def _changes(folder: Path, files: dict[str, str]) -> str:
    lines: list[str] = []
    for name, text in files.items():
        path = folder / name
        before = path.read_text() if path.exists() else ""
        lines += difflib.unified_diff(before.splitlines(True), text.splitlines(True), f"a/{name}", f"b/{name}")
    return "".join(lines)


def _format(given: argparse.Namespace) -> str:
    return given.format or (BY_NAME.get(given.output.suffix, "text") if given.output else "text")


def _put(given: argparse.Namespace, body: bytes) -> None:
    if given.output:
        given.output.write_bytes(body)
        _say(f"Wrote {given.output}")
    else:
        sys.stdout.buffer.write(body)
        sys.stdout.buffer.flush()


def _refuse_locked(folder: Path) -> None:
    from pulli.actions import Stopped
    from pulli.folder import writable

    if not writable(folder):
        advice = 'Give yourself the right to. With docker compose on Linux, add --user "$(id -u)" before cli.'
        raise Stopped(f"Pulli may not write to {folder.absolute()}", advice)


async def _act(given: argparse.Namespace) -> int:
    from pulli import actions
    from pulli.assembly import tools
    from pulli.exports import exported
    from pulli.folder import terraform_in, write_files
    from pulli.local import checking_tools
    from pulli.saying import told_all
    from pulli.settings import Settings

    settings = Settings()
    if given.command == "gen":
        if given.to.exists() and any(given.to.glob("*.tf")):
            raise actions.Stopped(f"There is Terraform in {given.to} already", "Name an empty folder.")
        _refuse_locked(given.to)
        given_tools = tools(settings)
        result = await actions.gen(given_tools, given.request, given.benchmark, given.answer, _progress)
        folder = given.to
    else:
        folder, files = given.folder, terraform_in(given.folder)
        if given.command == "fix" and not given.show:
            _refuse_locked(folder)
        given_tools = checking_tools(settings) if given.command == "check" else tools(settings)
        action = actions.check if given.command == "check" else actions.fix
        result = await action(given_tools, files, given.benchmark, _progress)

    if result.question:
        _say(result.question.text)
        for choice in result.question.choices:
            _say(f"  --answer {choice.id}: {choice.label}")
        return QUESTION
    assert result.verdict is not None
    kind = _format(given)
    text = told_all(result, given.advice)
    if given.command == "fix" and given.show:
        text += f"\n{_changes(folder, result.files)}"
    elif result.files:
        write_files(folder, result.files)
        _say(f"Wrote {', '.join(result.files)} in {folder}")
    if kind == "text":
        _put(given, text.encode())
    else:
        _put(given, exported(kind, given_tools.library, result))
        if given.output:
            sys.stdout.write(text)
    return CLOSED if result.verdict.passes else OPEN if result.verdict.checks else NOT_CHECKED


async def _gate(given: argparse.Namespace) -> int:
    from pulli.gate.run import gate
    from pulli.settings import Settings

    return CLOSED if await gate(Settings(), given.repository, given.base, given.output) else OPEN


async def _comment(given: argparse.Namespace) -> int:
    from pulli.gate.post import answer
    from pulli.library import Library
    from pulli.seal import Kolam
    from pulli.settings import Settings

    settings, event = Settings(), json.loads(given.event.read_text())
    _say(await answer(Library(settings.controls_dir), Kolam(settings.kolam_dir), given.results, event))
    return CLOSED


def _serve() -> int:
    from pulli.mcp import server

    server().run("stdio")
    return CLOSED


def main(arguments: Sequence[str] | None = None) -> int:
    given = _arguments().parse_args(arguments)
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="replace")
    if given.command in WRITING and not importlib.util.find_spec("pulli.stages.write"):
        _say("This copy of Pulli only checks. Use check, or the full Pulli to write and repair.")
        return NOT_CHECKED
    if given.command == "mcp":
        return _serve()
    from pulli.actions import Stopped
    from pulli.intake import NotReadable

    others: dict[str, Callable[[argparse.Namespace], Awaitable[int]]] = {"gate": _gate, "comment": _comment}
    work = others.get(given.command, _act)

    async def run() -> int:
        return await work(given)

    try:
        return asyncio.run(run())
    except (Stopped, NotReadable) as error:
        _say(f"{error.message}. {error.next_step}")
        return NOT_CHECKED
    except OSError as error:
        _say(f"{error.filename or 'A file'}: {error.strerror or error}")
        return NOT_CHECKED
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
