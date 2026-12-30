import re
from collections.abc import Sequence

from pulli import hcl
from pulli.intent import Assumption, IntentSpec, Sensitivity
from pulli.masking import masked, masked_lines
from pulli.shapes import Frozen

MAX_FILES = 20
MAX_BYTES = 200_000
MAX_CHECKS = 400
MAIN = "main.tf"
FILE_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,79}\.tf")
MARKER = re.compile(rf"^# file: ({FILE_NAME.pattern})[ \t]*$", re.MULTILINE)
UNSEEN = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff\ufffd]")
REGION = re.compile(r"^[ \t]*region[ \t]*=[ \t]*(?:\"([a-z0-9-]+)\"|var\.([\w-]+))", re.MULTILINE)
DEFAULT = re.compile(r"^[ \t]*default[ \t]*=[ \t]*\"([a-z0-9-]+)\"", re.MULTILINE)
WORDS = {
    "aws_s3_bucket": "bucket",
    "aws_cloudtrail": "audit trail",
    "aws_db_instance": "database",
    "aws_efs_file_system": "shared folder",
    "aws_instance": "server",
    "aws_vpc": "network",
    "aws_kms_key": "key",
    "aws_iam_role": "role",
    "aws_iam_group": "group",
    "aws_iam_account_password_policy": "password rules",
}
NO_REGION = "The code does not name a region."


class File(Frozen):
    name: str
    text: str


class Given(Frozen):
    code: str
    repair: bool
    files: tuple[str, ...] = (MAIN,)
    settings: str = ""
    masked: tuple[int, ...] = ()


class NotReadable(Exception):
    def __init__(self, message: str, next_step: str) -> None:
        super().__init__(message)
        self.message = message
        self.next_step = next_step


def _clean(file: File) -> str:
    if not FILE_NAME.fullmatch(file.name):
        name = UNSEEN.sub("", file.name)[:80]
        raise NotReadable(f"{name or 'A file'} is not a .tf file", "Pulli reads Terraform files that end in .tf.")
    text = file.text.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    if found := UNSEEN.search(text):
        line = text.count("\n", 0, found.start()) + 1
        raise NotReadable(
            f"Line {line} of {file.name} holds a character that nobody can see",
            "Such characters can make code read differently from what runs. Remove it and try again.",
        )
    return text.strip()


def _joined(files: Sequence[File]) -> str:
    if [file.name for file in files] == [MAIN]:
        return _clean(files[0])
    return "\n\n".join(f"# file: {file.name}\n{_clean(file)}" for file in files)


def _settings(code: str) -> list[hcl.Block]:
    return [
        block
        for block in hcl.blocks(code)
        if block.closed
        and (block.kind == "terraform" or (block.address == "provider.aws" and hcl.line_of(block, "alias") is None))
    ]


def take_in(files: Sequence[File], repair: bool) -> Given:
    if not files or len(files) > MAX_FILES:
        raise NotReadable(f"Pulli checks 1 to {MAX_FILES} files at once", "Send the files of one stack.")
    if sum(len(file.text.encode(errors="replace")) for file in files) > MAX_BYTES:
        raise NotReadable(f"This is more than {MAX_BYTES // 1000} KB of code", "Check it in smaller parts.")
    if len({file.name for file in files}) != len(files):
        raise NotReadable("Two files have the same name", "Give each file its own name.")
    code = masked(_joined(files))
    if not any(block.kind in {"resource", "module"} for block in hcl.blocks(code)):
        raise NotReadable("There is no resource in this code", "Give the files that create something on AWS.")
    settings = _settings(code)
    kept = hcl.without(code, settings)
    names = dict.fromkeys([MAIN, *MARKER.findall(kept)] if not MARKER.match(kept) else MARKER.findall(kept))
    return Given(
        code=kept,
        repair=repair,
        files=tuple(names),
        settings="\n\n".join(block.text for block in settings),
        masked=masked_lines(kept),
    )


def split(code: str) -> dict[str, str]:
    pieces = MARKER.split(code)
    files = {MAIN: pieces[0]} if pieces[0].strip() else {}
    for name, text in zip(pieces[1::2], pieces[2::2], strict=True):
        files[name] = "\n\n".join(filter(None, [files.get(name, "").strip(), text.strip()]))
    return {name: text.strip() + "\n" for name, text in files.items()}


def _region(given: Given) -> str | None:
    found = REGION.search(given.settings)
    if found is None or found[1]:
        return found and found[1]
    blocks = (block for block in hcl.blocks(given.code) if block.address == f"variable.{found[2]}")
    default = next((DEFAULT.search(block.text) for block in blocks), None)
    return default and default[1]


def read(given: Given, default_region: str) -> IntentSpec:
    declared = [block.address for block in hcl.blocks(given.code) if block.kind in {"resource", "module"}]
    region = _region(given)
    return IntentSpec(
        title="submitted-code",
        sensitivity=Sensitivity.INTERNAL,
        region=region or default_region,
        assumptions=() if region else (Assumption(field="region", because=NO_REGION),),
        declared=tuple(dict.fromkeys(declared)),
    )


def named(given: Given) -> str:
    labels = [block.labels for block in hcl.blocks(given.code) if block.kind == "resource"]
    main = [f"{name} {WORDS[kind]}" for kind, name in labels if kind in WORDS]
    parts = list(dict.fromkeys(main or [f"{kind}.{name}" for kind, name in labels]))
    if len(parts) > 3:
        parts = [*parts[:2], f"{len(parts) - 2} more"]
    said = " and ".join(filter(None, [", ".join(parts[:-1]), *parts[-1:]]))
    return f"Submitted code: {said[:180]}" if said else "Submitted code"
