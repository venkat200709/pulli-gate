import re

from pulli import hcl

MASK = "MASKED_BY_PULLI"
NAMED = r"(?:password|passwd|secret|secret_key|secret_string|access_key|api_key|private_key|token)"
CREDENTIAL = rf"[\w-]*{NAMED}"
SECRETS = (
    ("an AWS access key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("a private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("an access token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_\w{60,}|xox[abprs]-[\w-]{10,})")),
    (
        "a password or token",
        re.compile(
            rf"^[ \t]*\"?{CREDENTIAL}\"?[ \t]*[=:][ \t]*\"(?!\$\{{|true\"|false\")[^\"\n]{{4,}}\"",
            re.IGNORECASE | re.MULTILINE,
        ),
    ),
)
SECRET_DEFAULT = re.compile(r"^[ \t]*default[ \t]*=[ \t]*\"[^\"\n]{4,}\"", re.MULTILINE)
WHOLE = (
    SECRETS[0][1],
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.DOTALL),
    SECRETS[2][1],
    re.compile(r"(?<![\w-])eyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]{8,}"),
)
INSIDE = (
    re.compile(
        rf"(?P<before>{NAMED}\\?\"?[ \t]*[=:][ \t]*\\?\")(?!\$\{{|true\\?\"|false\\?\")(?P<value>[^\"\\\n]{{4,}})",
        re.IGNORECASE,
    ),
    re.compile(
        rf"(?P<before>(?<![\w.-]){CREDENTIAL}=\\?['\"]?)(?P<value>(?!\$|[a-z_]+\.[a-z_]|[a-z_]+\()[^\s'\"\\]{{4,}})",
        re.IGNORECASE,
    ),
    re.compile(r"(?P<before>\b[a-z][a-z0-9+.-]{0,30}://[^\s:/@\"]*:)(?P<value>(?!\$)[^\s@/\"]+)(?=@)", re.IGNORECASE),
)


def _defaults(text: str) -> str:
    for block in reversed(hcl.blocks(text)):
        if block.kind == "variable" and block.labels and re.search(NAMED, block.labels[0], re.IGNORECASE):
            hidden = SECRET_DEFAULT.sub(lambda found: re.sub(r"\"[^\"]*\"", f'"{MASK}"', found[0]), block.text)
            text = text[: block.start] + hidden + text[block.end :]
    return text


def masked(text: str) -> str:
    for pattern in WHOLE:
        text = pattern.sub(MASK, text)
    for pattern in INSIDE:
        text = pattern.sub(rf"\g<before>{MASK}", text)
    return _defaults(text)


def masked_lines(text: str) -> tuple[int, ...]:
    return tuple(number for number, line in enumerate(text.splitlines(), 1) if MASK in line)
