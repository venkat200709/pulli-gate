import re

from pulli import hcl

TEXT = r'"((?:[^"\\\n]|\\.)*)"'
OF_AN_ACCOUNT = r"(?<![\w.-])\d{12}(?![\w-])"
AN_ID = r"^(?:ami|eipalloc|eni|i|igw|nat|rtb|sg|snap|subnet|tgw|vol|vpc|vpce)-[0-9a-z]{4,17}$"
A_BUCKET = r"^arn:aws[\w-]*:s3:::([a-z0-9][a-z0-9.-]+)"
NOWHERE = r"\bexample\.(?:com|net|org)\b|github\.com/(?:example|your|my)[\w-]*/"
A_PACKAGE = r"^[\w./-]+\.(?:jar|zip)$"
MOST, LONGEST = 20, 120


def _invented(text: str, request: str, code: str) -> bool:
    if text in request or "${" in text:
        return False
    if re.search(OF_AN_ACCOUNT, text):
        return not all(number in request for number in re.findall(OF_AN_ACCOUNT, text))
    if bucket := re.match(A_BUCKET, text):
        return bucket[1] not in request and f'= "{bucket[1]}"' not in code
    return any(re.search(shape, text) for shape in (AN_ID, NOWHERE, A_PACKAGE))


def invented(request: str, code: str) -> tuple[str, ...]:
    found = [
        f"{text[:LONGEST]} in {block.address}"
        for block in hcl.blocks(code)
        for text in re.findall(TEXT, block.text)
        if _invented(text, request, code)
    ]
    return tuple(dict.fromkeys(found))[:MOST]
