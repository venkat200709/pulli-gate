from collections.abc import Iterable
from pathlib import Path

from pulli.intake import MAX_BYTES, File, NotReadable

UNREAD = (".tf.json", ".tofu", ".tofu.json", ".auto.tfvars", ".auto.tfvars.json")
UNREAD_NAMES = {"terraform.tfvars", "terraform.tfvars.json"}


def _ignored(name: str) -> bool:
    return name.startswith(".") or name.endswith("~") or (name.startswith("#") and name.endswith("#"))


def unread(name: str) -> bool:
    return not _ignored(name) and (name in UNREAD_NAMES or name.endswith(UNREAD))


def loaded(name: str) -> bool:
    return not _ignored(name) and (name.endswith(".tf") or unread(name))


def refuse_unread(names: Iterable[str]) -> None:
    for name in sorted(names):
        if unread(name):
            raise NotReadable(
                f"Terraform reads {name[:80]}, and Pulli cannot",
                "Checking the other files alone would prove nothing. Move what it holds into a .tf file.",
            )


def not_a_file(name: str) -> NotReadable:
    return NotReadable(f"{name[:80]} is a link to another place", "Put the code itself into the folder.")


def terraform_in(folder: Path) -> list[File]:
    if not folder.is_dir():
        raise NotReadable(f"There is no folder {folder}", "Give the folder that holds the .tf files of one stack.")
    names = sorted(item.name for item in folder.iterdir() if loaded(item.name) and not item.is_dir())
    refuse_unread(names)
    if not names:
        raise NotReadable(f"There is no .tf file in {folder}", "Give the folder that holds the files of one stack.")
    return [File(name=name, text=_text(folder / name)) for name in names]


def _text(path: Path) -> str:
    if path.is_symlink() or not path.is_file():
        raise not_a_file(path.name)
    if path.stat().st_size > MAX_BYTES:
        raise NotReadable(f"{path.name} is larger than {MAX_BYTES // 1000} KB", "Check it in smaller parts.")
    return as_text(path.name, path.read_bytes())


def as_text(name: str, body: bytes) -> str:
    try:
        return body.decode()
    except UnicodeDecodeError as error:
        raise NotReadable(f"{name[:80]} is not a text file", "Save it as UTF-8.") from error


def write_files(folder: Path, files: dict[str, str]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        path = folder / name
        if path.is_symlink():
            raise not_a_file(name)
        beside = folder / f".{name}.pulli"
        beside.write_text(text, newline="")
        beside.replace(path)
