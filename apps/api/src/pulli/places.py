import posixpath
import re
from collections.abc import Sequence

from pulli import hcl
from pulli.intake import File
from pulli.modules import folder_of, folders, scoped
from pulli.shapes import Frozen


class Place(Frozen):
    file: str
    line: int


def within(folder: str, file: str) -> str:
    return posixpath.normpath(posixpath.join(folder, file))


def plain_lines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def squeezed(text: str) -> str:
    return re.sub(r"\s+", "", text)


class Places:
    def __init__(self, files: Sequence[File], code: str) -> None:
        self._texts = {file.name: plain_lines(file.text) for file in files}
        self._homes = {
            (folder_of(name), block.address): (name, block)
            for name, text in self._texts.items()
            if not name.endswith(".tfvars")
            for block in hcl.blocks(text)
        }
        self._blocks = [(folder, block) for folder, blocks in folders(code).items() for block in blocks]
        starts = {block.start: folder for folder, block in self._blocks}
        self._called = {block.address: (starts[block.start], block.local) for block in scoped(code)}
        self._lines = code.split("\n")

    def of(self, line: int | None) -> Place | None:
        if line is None or not 0 < line <= len(self._lines):
            return None
        inside = [(folder, item) for folder, item in self._blocks if item.line <= line <= item.last_line]
        said = squeezed(self._lines[line - 1])
        key = (inside[0][0], inside[0][1].address) if inside else None
        if key not in self._homes:
            return self._anywhere(said)
        block, (name, home) = inside[0][1], self._homes[key]
        return Place(file=name, line=home.line + _nearest(home.text.split("\n"), said, line - block.line))

    def block(self, address: str) -> Place | None:
        found = self._homes.get(self._called.get(address, (".", address)))
        return Place(file=found[0], line=found[1].line) if found else None

    def _anywhere(self, said: str) -> Place | None:
        for name, text in self._texts.items() if said else ():
            for number, line in enumerate(text.split("\n"), 1):
                if squeezed(line) == said:
                    return Place(file=name, line=number)
        return None


def _nearest(lines: list[str], said: str, at: int) -> int:
    same = [number for number, line in enumerate(lines) if squeezed(line) == said]
    return min(same, key=lambda number: abs(number - at)) if same else min(at, len(lines) - 1)
