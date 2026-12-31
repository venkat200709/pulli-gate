import re
from collections.abc import Iterable

from pulli import hcl
from pulli.intent import AskedSetting, Extra, IntentSpec
from pulli.places import squeezed

FILLERS = {"a", "an", "basic", "example", "my", "new", "our", "resource", "sample", "simple", "the"}
Wish = Extra | AskedSetting


def of(intent: IntentSpec | None) -> tuple[Wish, ...]:
    return (*intent.settings, *intent.extras) if intent else ()


def _set(block: hcl.Block, wish: AskedSetting) -> bool:
    if wish.value is None:
        inside = block.text[block.text.index("{") + 1 : block.text.rindex("}")]
        return any(wish.setting in {item.kind, *item.labels[:1]} for item in hcl.blocks(inside))
    place = hcl.settings(block.text).get(wish.setting)
    return place is not None and squeezed(block.text[place[0] : place[1]]) == squeezed(wish.value)


def met(wish: Wish, code: str) -> bool:
    block = next((item for item in hcl.blocks(code) if item.address == wish.address), None)
    return block is not None and (isinstance(wish, Extra) or _set(block, wish))


def unmet(intent: IntentSpec | None, code: str, given_up: Iterable[str] = ()) -> tuple[Wish, ...]:
    gone = set(given_up)
    return tuple(wish for wish in of(intent) if wish.id not in gone and not met(wish, code))


def said(wish: Wish) -> str:
    return wish.address if isinstance(wish, Extra) else f"{wish.said} on {wish.address}"


def names(text: str, setting: str) -> bool:
    return re.search(rf"(?<![\w-]){re.escape(setting)}(?![\w-])", text) is not None
