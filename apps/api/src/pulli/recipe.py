import hashlib
import json
from importlib.metadata import version
from importlib.resources import files

from pulli.shapes import Frozen, Options

VERSION = version("pulli")


class Recipe(Frozen):
    id: str
    pulli: str
    model: str
    prompts: str
    library: str
    index: str


def _short(*parts: object) -> str:
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:12]


def _prompts() -> str:
    kept = {path.name: path.read_text() for path in files("pulli.prompts").iterdir() if path.name.endswith(".md")}
    return _short(kept)


def recipe(model: str, options: Options, library: str, index: str) -> Recipe:
    prompts = _prompts()
    return Recipe(
        id=_short(VERSION, model, options, prompts, library, index),
        pulli=VERSION,
        model=model,
        prompts=prompts,
        library=library,
        index=index,
    )
