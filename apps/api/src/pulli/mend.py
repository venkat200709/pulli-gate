from collections.abc import Sequence

from pulli import hcl
from pulli.intake import File, split
from pulli.masking import MASK
from pulli.places import plain_lines, squeezed


class NotMended(Exception):
    pass


def _home(block: hcl.Block, files: dict[str, str], hint: str) -> tuple[str, int]:
    for name, text in files.items():
        near = [item for item in hcl.blocks(text) if hcl.mentions(block, item.address)]
        if near:
            return name, near[-1].end
    name = hint if hint in files else list(files)[-1]
    return name, len(files[name].rstrip())


def _changed(text: str, wanted: dict[str, hcl.Block], ours: set[str]) -> str:
    for block in reversed(hcl.blocks(text)):
        if block.address not in ours:
            continue
        new = wanted.get(block.address)
        if new is None:
            text = text[: block.start].rstrip() + "\n\n" + text[block.end :].lstrip()
        elif squeezed(new.text) != squeezed(block.text):
            text = text[: block.start] + new.text + text[block.end :]
    return text


def mended(files: Sequence[File], before: str, after: str) -> dict[str, str]:
    ours = {block.address for block in hcl.blocks(before)}
    wanted = {block.address: block for block in hcl.blocks(after)}
    texts = {file.name: _changed(plain_lines(file.text), wanted, ours) for file in files}
    added = [(hint, block) for hint, piece in split(after).items() for block in hcl.blocks(piece)]
    for hint, block in reversed(added):
        if block.address not in ours:
            name, at = _home(block, texts, hint)
            texts[name] = f"{texts[name][:at]}\n\n{block.text}\n\n{texts[name][at:].lstrip()}".rstrip() + "\n"
    found: dict[str, str] = {}
    for file in files:
        if texts[file.name] != plain_lines(file.text):
            if MASK in texts[file.name]:
                raise NotMended("The code holds a secret, so nothing was written")
            text = texts[file.name]
            found[file.name] = text.replace("\n", "\r\n") if "\r\n" in file.text else text
    return found
