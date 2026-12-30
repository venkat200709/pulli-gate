import re
from collections.abc import Sequence

from pulli import hcl
from pulli.intent import Assumption, IntentSpec, Sensitivity
from pulli.masking import masked, masked_lines
from pulli.modules import (
    MAIN,
    MARKER,
    PATH,
    NotInside,
    beside,
    folders,
    in_one_place,
    missing,
    scoped,
    unmarked,
)
from pulli.shapes import Frozen

MAX_FILES = 60
MAX_BYTES = 200_000
MAX_CHECKS = 400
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
ONLY_CHECKED = "Pulli repairs plain stacks, and this one uses modules or files with values"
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

    @property
    def is_plain(self) -> bool:
        return not any(map(beside, self.files))


class NotReadable(Exception):
    def __init__(self, message: str, next_step: str) -> None:
        super().__init__(message)
        self.message = message
        self.next_step = next_step


def _clean(file: File) -> str:
    if not PATH.fullmatch(file.name):
        name = UNSEEN.sub("", file.name)[:80]
        raise NotReadable(f"{name or 'A file'} is not a .tf file", "Pulli reads Terraform files that end in .tf.")
    text = file.text.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    if found := UNSEEN.search(text):
        line = text.count("\n", 0, found.start()) + 1
        raise NotReadable(
            f"Line {line} of {file.name} holds a character that nobody can see",
            "Such characters can make code read differently from what runs. Remove it and try again.",
        )
    return (unmarked if beside(file.name) else in_one_place)(text).strip()


def _joined(files: Sequence[File]) -> str:
    if [file.name for file in files] == [MAIN]:
        return _clean(files[0])
    return "\n\n".join(f"# file: {file.name}\n{_clean(file)}" for file in sorted(files, key=lambda it: beside(it.name)))


def _is_setting(block: hcl.Block) -> bool:
    ours = block.address == "provider.aws" and hcl.line_of(block, "alias") is None
    return block.closed and (block.kind == "terraform" or ours)


def _settings(code: str) -> tuple[list[hcl.Block], list[hcl.Block]]:
    homes = folders(code)
    own = [block for block in homes["."] if _is_setting(block)]
    theirs = [block for home, blocks in homes.items() for block in blocks if home != "." and block.kind == "terraform"]
    return own, [block for block in theirs if block.closed]


def _with_every_module(files: Sequence[File], code: str) -> None:
    try:
        left = missing({file.name: file.text for file in files})
        scoped(code)
    except NotInside as error:
        raise NotReadable(str(error), "Pulli reads modules that lie in the same repository.") from error
    if left:
        said = f"The module in {sorted(left)[0][:80]} is not among these files"
        raise NotReadable(said, "Check the folder with pulli check or the gate, which read the modules beside it.")


def take_in(files: Sequence[File], repair: bool) -> Given:
    if not files or len(files) > MAX_FILES:
        raise NotReadable(f"Pulli checks 1 to {MAX_FILES} files at once", "Send the files of one stack.")
    if sum(len(file.text.encode(errors="replace")) for file in files) > MAX_BYTES:
        raise NotReadable(f"This is more than {MAX_BYTES // 1000} KB of code", "Check it in smaller parts.")
    if len({file.name for file in files}) != len(files):
        raise NotReadable("Two files have the same name", "Give each file its own name.")
    code = masked(_joined(files))
    if repair and any(beside(file.name) for file in files):
        raise NotReadable(ONLY_CHECKED, "Check it without a repair, and change the lines that Pulli names.")
    if not any(block.kind in {"resource", "module"} for block in folders(code)["."]):
        raise NotReadable("There is no resource in this code", "Give the files that create something on AWS.")
    _with_every_module(files, code)
    settings, others = _settings(code)
    kept = hcl.without(code, [*settings, *others])
    marked = [found[1] for found in MARKER.finditer(kept)]
    names = dict.fromkeys([MAIN, *marked] if not MARKER.match(kept) else marked)
    return Given(
        code=kept,
        repair=repair,
        files=tuple(names),
        settings="\n\n".join(block.text for block in settings),
        masked=masked_lines(kept),
    )


def split(code: str) -> dict[str, str]:
    pieces = MARKER.split(code)
    files = {MAIN: pieces[0]} if pieces[0].strip() else dict[str, str]()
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
    declared = [block.address for block in folders(given.code)["."] if block.kind in {"resource", "module"}]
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
