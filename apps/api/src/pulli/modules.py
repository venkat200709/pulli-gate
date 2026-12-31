import posixpath
import re
from collections.abc import Iterator
from dataclasses import replace

from pulli import hcl

MAIN = "main.tf"
FILE_NAME = r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,79}\.tf"
VALUES_NAME = r"(?:terraform|[A-Za-z0-9_][A-Za-z0-9_.-]{0,79}\.auto)\.tfvars"
UP, DEEPEST, MOST_CALLS = "../", 8, 100
FOLDER = rf"(?:\.\./){{0,{DEEPEST}}}(?:[A-Za-z0-9_][A-Za-z0-9_.-]{{0,79}}/)*"
PATH = re.compile(rf"{FOLDER}{FILE_NAME}|{VALUES_NAME}")
MARKER = re.compile(rf"^# file: ({PATH.pattern})[ \t]*$", re.MULTILINE)
MARKED = re.compile(r"^# file: (?=.*\.(?:tf|tfvars)[ \t]*$)", re.MULTILINE)
MARKED_BESIDE = re.compile(r"^# file: (?=.*(?:/.*\.tf|\.tfvars)[ \t]*$)", re.MULTILINE)
LITERAL = re.compile(r"\"([^\"$%\\]*)\"")


def unmarked(text: str) -> str:
    return MARKED.sub("#  file: ", text)


def in_one_place(text: str) -> str:
    return MARKED_BESIDE.sub("#  file: ", text)


class NotInside(Exception):
    pass


def source_of(call: hcl.Block) -> str | None:
    place = hcl.settings(call.text).get("source")
    found = LITERAL.fullmatch(call.text[place[0] : place[1]].strip()) if place else None
    return found[1] if found else None


def is_local(source: str | None) -> bool:
    return source is not None and source.startswith(("./", UP))


def folder_of(path: str) -> str:
    return posixpath.dirname(path) or "."


def beside(name: str) -> bool:
    return "/" in name or name.endswith(".tfvars")


def called(text: str, folder: str) -> dict[str, str]:
    found: dict[str, str] = {}
    for block in hcl.blocks(text):
        if block.kind == "module" and block.labels and is_local(source := source_of(block)):
            home = posixpath.normpath(posixpath.join(folder, source or ""))
            if not re.fullmatch(FOLDER, f"{home}/") and home != ".":
                raise NotInside(f"The module {block.labels[0][:80]} is in a place that Pulli does not read")
            found[block.labels[0]] = home
    return found


def missing(texts: dict[str, str]) -> set[str]:
    have = {folder_of(name) for name in texts if not name.endswith(".tfvars")}
    wanted = {home for name, text in texts.items() for home in called(text, folder_of(name)).values()}
    return wanted - have


def apart(code: str) -> dict[str, str]:
    pieces = MARKER.split(code)
    if not any(map(beside, pieces[1::2])):
        return {MAIN: code}
    root, others = [pieces[0]], dict[str, str]()
    for name, text in zip(pieces[1::2], pieces[2::2], strict=True):
        if beside(name):
            others[name] = text.removeprefix("\n").rstrip() + "\n"
        else:
            root.append(f"# file: {name}{text}")
    return {MAIN: "".join(root).rstrip() + "\n", **others}


def together(files: dict[str, str]) -> str:
    root = files[MAIN].rstrip()
    others = [f"# file: {name}\n{text.rstrip()}" for name, text in files.items() if name != MAIN]
    return "\n\n".join([root, *others]) + "\n" if others else files[MAIN]


def line_in(code: str, name: str | None, line: int | None) -> int | None:
    if line is None or name in {None, MAIN}:
        return line
    marker = next((found for found in MARKER.finditer(code) if found[1] == name), None)
    return code.count("\n", 0, marker.start()) + 1 + line if marker else None


def _homes(code: str) -> dict[str, list[hcl.Block]]:
    marks = [(0, MAIN), *((found.start(), found[1]) for found in MARKER.finditer(code))]
    homes: dict[str, list[hcl.Block]] = {".": []}
    for block in hcl.blocks(code):
        name = next(name for at, name in reversed(marks) if at <= block.start)
        homes.setdefault(folder_of(name), []).append(block)
    return homes


def folders(code: str) -> dict[str, list[hcl.Block]]:
    return _homes(code) if MARKER.search(code) else {".": hcl.blocks(code)}


def scoped(code: str) -> list[hcl.Block]:
    homes = folders(code)

    def inside(folder: str, prefix: str, above: tuple[str, ...]) -> Iterator[hcl.Block]:
        for block in homes.get(folder, []):
            yield replace(block, prefix=prefix)
            source = source_of(block) if block.kind == "module" and block.labels else None
            if source and is_local(source):
                home = posixpath.normpath(posixpath.join(folder, source))
                if home in (*above, folder):
                    raise NotInside(f"The module {block.labels[0][:80]} calls itself")
                yield from inside(home, f"{prefix}module.{block.labels[0]}.", (*above, folder))

    found = list[hcl.Block]()
    for block in inside(".", "", ()):
        found.append(block)
        if sum(item.kind == "module" for item in found) > MOST_CALLS:
            raise NotInside(f"This stack calls more than {MOST_CALLS} modules")
    return found
