import os
from collections.abc import Iterable
from pathlib import Path

from pulli.intake import MAX_BYTES, File, NotReadable
from pulli.modules import NotInside, missing

UNREAD = (".tf.json", ".tofu", ".tofu.json", ".auto.tfvars.json")
UNREAD_NAMES = {"terraform.tfvars.json"}
READ = (".tf", ".auto.tfvars")
READ_NAMES = {"terraform.tfvars"}


def _ignored(name: str) -> bool:
    return name.startswith(".") or name.endswith("~") or (name.startswith("#") and name.endswith("#"))


def unread(name: str) -> bool:
    return not _ignored(name) and (name in UNREAD_NAMES or name.endswith(UNREAD))


def loaded(name: str) -> bool:
    return not _ignored(name) and (name in READ_NAMES or name.endswith(READ) or unread(name))


def loaded_in_a_module(name: str) -> bool:
    return loaded(name) and not name.endswith((".tfvars", ".tfvars.json"))


def refuse_unread(names: Iterable[str]) -> None:
    for name in sorted(names):
        if unread(name):
            raise NotReadable(
                f"Terraform reads {name[:80]}, and Pulli cannot",
                "Checking the other files alone would prove nothing. Move what it holds into a .tf file.",
            )


def not_a_file(name: str) -> NotReadable:
    return NotReadable(f"{name[:80]} is a link to another place", "Put the code itself into the folder.")


def terraform_in(folder: Path, within: Path | None = None) -> list[File]:
    if not folder.is_dir():
        raise NotReadable(f"There is no folder {folder}", "Give the folder that holds the .tf files of one stack.")
    names = sorted(item.name for item in folder.iterdir() if loaded(item.name) and not item.is_dir())
    refuse_unread(names)
    if not names:
        raise NotReadable(f"There is no .tf file in {folder}", "Give the folder that holds the files of one stack.")
    files = [File(name=name, text=_text(folder / name)) for name in names]
    top = within or _repository_of(folder)
    while left := homes_missing(files):
        for home in left:
            files += _module(folder, home, top)
    return files


def homes_missing(files: list[File]) -> list[str]:
    try:
        return sorted(missing({file.name: file.text for file in files}))
    except NotInside as error:
        raise NotReadable(str(error), "Pulli reads modules that lie in the same repository.") from error


def _repository_of(folder: Path) -> Path | None:
    whole = folder.resolve()
    return next((place for place in (whole, *whole.parents) if (place / ".git").exists()), None)


def _module(folder: Path, home: str, top: Path | None) -> list[File]:
    place = folder / home
    if place.is_symlink() or not place.is_dir():
        raise no_module(home)
    if top and not place.resolve().is_relative_to(top):
        raise NotReadable(f"The module in {home[:80]} is outside this repository", "Put it into the repository.")
    names = sorted(item.name for item in place.iterdir() if loaded_in_a_module(item.name) and not item.is_dir())
    refuse_unread(names)
    if not names:
        raise no_module(home)
    return [File(name=f"{home}/{name}", text=_text(place / name)) for name in names]


def no_module(home: str) -> NotReadable:
    return NotReadable(f"There is no module in {home[:80]}", "Check the source of the module.")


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


def writable(folder: Path) -> bool:
    whole = folder.absolute()
    return os.access(next(place for place in (whole, *whole.parents) if place.exists()), os.W_OK)


def write_files(folder: Path, files: dict[str, str]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        path = folder / name
        if path.is_symlink():
            raise not_a_file(name)
        beside = folder / f".{name}.pulli"
        beside.write_text(text, newline="")
        beside.replace(path)
