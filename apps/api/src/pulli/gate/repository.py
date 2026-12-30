import asyncio
import posixpath
from pathlib import Path

from pulli.actions import Stopped
from pulli.folder import as_text, loaded, not_a_file, refuse_unread
from pulli.intake import MAX_BYTES, MAX_FILES, File, NotReadable
from pulli.shapes import Frozen

FILES = {"100644", "100755"}
SECONDS = 60


class Entry(Frozen):
    path: str
    mode: str
    digest: str
    size: int

    @property
    def name(self) -> str:
        return posixpath.basename(self.path)


def folder_of(path: str) -> str:
    return posixpath.dirname(path) or "."


class Repository:
    def __init__(self, home: Path) -> None:
        self.home = home

    async def _git(self, *args: str) -> bytes:
        pipe = asyncio.subprocess.PIPE
        try:
            process = await asyncio.create_subprocess_exec("git", "-C", str(self.home), *args, stdout=pipe, stderr=pipe)
        except FileNotFoundError as error:
            raise Stopped("Git is not installed", "Install Git and try again.") from error
        async with asyncio.timeout(SECONDS):
            said, trouble = await process.communicate()
        if process.returncode:
            raise Stopped(f"Git refused {args[0]}: {trouble.decode(errors='replace').strip()[-200:]}", "")
        return said

    async def commit(self, name: str) -> str:
        try:
            said = await self._git("rev-parse", "--verify", "--quiet", "--end-of-options", f"{name}^{{commit}}")
        except Stopped as error:
            raise Stopped(f"There is no commit {name[:80]} here", "Fetch it, or name another one.") from error
        return said.decode().strip()

    async def tree(self, commit: str) -> dict[str, Entry]:
        said = await self._git("ls-tree", "-r", "-z", "-l", "--full-tree", commit)
        found: dict[str, Entry] = {}
        for line in said.decode(errors="replace").split("\0"):
            if line:
                about, path = line.split("\t", 1)
                mode, _, digest, size = about.split()
                found[path] = Entry(path=path, mode=mode, digest=digest, size=0 if size == "-" else int(size))
        return found

    async def changed(self, base: str, head: str) -> set[str]:
        said = await self._git("diff", "--name-only", "--no-renames", "--no-ext-diff", "-z", base, head)
        return {path for path in said.decode(errors="replace").split("\0") if path}

    async def read(self, entry: Entry) -> str:
        if entry.mode not in FILES:
            raise not_a_file(entry.name)
        if entry.size > MAX_BYTES:
            raise NotReadable(
                f"{entry.name[:80]} is larger than {MAX_BYTES // 1000} KB", "Split it into smaller stacks."
            )
        return as_text(entry.name, await self._git("cat-file", "blob", entry.digest))

    async def files(self, entries: list[Entry]) -> list[File]:
        refuse_unread(entry.name for entry in entries)
        if len(entries) > MAX_FILES:
            raise NotReadable(f"Pulli checks at most {MAX_FILES} files in one folder", "Split it into smaller stacks.")
        return [File(name=entry.name, text=await self.read(entry)) for entry in sorted(entries, key=lambda it: it.name)]


def stacks_in(tree: dict[str, Entry]) -> dict[str, list[Entry]]:
    found: dict[str, list[Entry]] = {}
    for entry in tree.values():
        if loaded(entry.name):
            found.setdefault(folder_of(entry.path), []).append(entry)
    return dict(sorted(found.items()))
