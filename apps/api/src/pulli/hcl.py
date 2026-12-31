import json
import re
from dataclasses import dataclass

HEREDOC = re.compile(r"<<-?\s*\"?([A-Za-z_][A-Za-z0-9_]*)\"?[^\n]*\n")
OPENING = re.compile(r"[ \t]*([a-z_][a-z0-9_]*)((?:[ \t]+(?:\"[^\"\n]*\"|[A-Za-z_][\w-]*))*)[ \t]*\{")
SETTING = re.compile(r"[ \t]*([A-Za-z_][\w-]*)[ \t]*=(?!=)[ \t]*")
MOST_NESTED = 40


@dataclass(frozen=True)
class Block:
    kind: str
    labels: tuple[str, ...]
    text: str
    start: int
    line: int
    closed: bool
    prefix: str = ""

    @property
    def end(self) -> int:
        return self.start + len(self.text)

    @property
    def type(self) -> str:
        return self.labels[0] if self.labels else ""

    @property
    def last_line(self) -> int:
        return self.line + self.text.count("\n")

    @property
    def local(self) -> str:
        return ".".join(self.labels if self.kind == "resource" else (self.kind, *self.labels))

    @property
    def address(self) -> str:
        return self.prefix + self.local


def _after_string(text: str, at: int, deep: int) -> int:
    if deep > MOST_NESTED:
        return len(text)
    at += 1
    while at < len(text) and text[at] != "\n":
        if text[at] == "\\":
            at += 2
        elif text[at] == '"':
            return at + 1
        elif text.startswith(("${", "%{"), at) and text[at - 1] != text[at]:
            at = _after_braces(text, at + 1, deep + 1)[0]
        else:
            at += 1
    return at


def _after_comment(text: str, at: int) -> int:
    if text.startswith("/*", at):
        end = text.find("*/", at + 2)
        return len(text) if end < 0 else end + 2
    end = text.find("\n", at)
    return len(text) if end < 0 else end


def _skip(text: str, at: int, deep: int = 0) -> int:
    if text[at] == '"':
        return _after_string(text, at, deep)
    if text[at] == "#" or text.startswith(("//", "/*"), at):
        return _after_comment(text, at)
    if text.startswith("<<", at) and (opening := HEREDOC.match(text, at)):
        closing = re.compile(rf"^[ \t]*{re.escape(opening[1])}[ \t]*$", re.MULTILINE).search(text, opening.end())
        return closing.end() if closing else len(text)
    return at


def _after_braces(text: str, at: int, deep: int = 0) -> tuple[int, bool]:
    depth = 0
    while at < len(text):
        skipped = _skip(text, at, deep)
        if skipped != at:
            at = skipped
            continue
        depth += {"{": 1, "}": -1}.get(text[at], 0)
        at += 1
        if depth == 0:
            return at, True
    return at, False


def blocks(text: str) -> list[Block]:
    found: list[Block] = []
    at = 0
    while at < len(text):
        skipped = _skip(text, at)
        if skipped != at:
            at = skipped
            continue
        opening = OPENING.match(text, at) if at == 0 or text[at - 1] == "\n" else None
        if opening is None:
            at += 1
            continue
        start = opening.start(1)
        end, closed = _after_braces(text, opening.end() - 1)
        labels = tuple(label.strip('"') for label in re.findall(r"\"[^\"\n]*\"|[A-Za-z_][\w-]*", opening[2]))
        found.append(Block(opening[1], labels, text[start:end], start, text.count("\n", 0, start) + 1, closed))
        at = end
    return found


def without_comments(text: str) -> str:
    kept: list[str] = []
    at = 0
    while at < len(text):
        end = _skip(text, at)
        if end == at:
            end = at + 1
        elif text[at] in "#/":
            at = end
            continue
        kept.append(text[at:end])
        at = end
    return "\n".join(line.rstrip(" \t") for line in "".join(kept).split("\n"))


def without(text: str, unwanted: list[Block]) -> str:
    for block in sorted(unwanted, key=lambda block: block.start, reverse=True):
        text = text[: block.start].rstrip() + "\n\n" + text[block.end :].lstrip()
    return text.strip() + "\n" if text.strip() else ""


def splice(text: str, changes: str) -> str:
    incoming = {block.address: block.text for block in blocks(changes)}
    kept = {block.address for block in blocks(text)}
    for block in reversed(blocks(text)):
        if block.address in incoming:
            text = text[: block.start] + incoming[block.address] + text[block.end :]
    added = [body for address, body in incoming.items() if address not in kept]
    return "\n\n".join([text.strip(), *added]).strip() + "\n"


def line_of(block: Block, key: str) -> int | None:
    found = re.search(rf"^[ \t]*\"?{re.escape(key)}s?\"?[ \t]*[={{]", block.text, re.MULTILINE | re.IGNORECASE)
    return block.line + block.text.count("\n", 0, found.start()) if found else None


def settings(text: str) -> dict[str, tuple[int, int]]:
    found: dict[str, tuple[int, int]] = {}
    at, depth, name = 0, 0, None
    while at < len(text):
        if depth == 1 and text[at - 1] == "\n" and (setting := SETTING.match(text, at)):
            name, at = setting[1], setting.end()
            found[name] = (at, at)
        skipped = _skip(text, at)
        if skipped == at:
            if text[at] == "\n" and depth == 1:
                name = None
            depth += {"{": 1, "[": 1, "(": 1, "}": -1, "]": -1, ")": -1}.get(text[at], 0)
            skipped = at + 1
        elif text[at] in "#/":
            at = skipped
            continue
        if name and depth and not text[at:skipped].isspace():
            found[name] = (found[name][0], skipped)
        at = skipped
    return found


def with_setting(text: str, name: str, value: str) -> str:
    if name in (known := settings(text)):
        start, end = known[name]
        return text[:start] + value + text[end:]
    body = text.rstrip().removesuffix("}").rstrip()
    return f"{body}\n  {name} = {value}\n}}"


def quoted(value: str) -> str:
    return json.dumps(value, ensure_ascii=False).replace("${", "$${").replace("%{", "%%{")


def mentions(block: Block, address: str) -> bool:
    return re.search(rf"(?<![\w.]){re.escape(address)}(?![\w-])", block.text) is not None


def renamed(text: str, kind: str, label: str, name: str) -> str:
    text = text.replace(f'"{kind}" "{label}"', f'"{kind}" "{name}"')
    return re.sub(rf"(?<![\w.])((?:data\.)?{re.escape(kind)})\.{re.escape(label)}(?![\w-])", rf"\1.{name}", text)


def around(text: str, address: str) -> list[Block]:
    found = blocks(text)
    near = {block.address for block in found if block.address == address or mentions(block, address)}
    for block in found:
        if block.address in near:
            near |= {other.address for other in found if mentions(block, other.address)}
    return [block for block in found if block.address in near]
