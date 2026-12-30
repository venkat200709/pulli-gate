import secrets

ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"
RUN_ID = r"^[a-z2-9]{4}-[a-z2-9]{4}$"


def new_id() -> str:
    letters = "".join(secrets.choice(ALPHABET) for _ in range(8))
    return f"{letters[:4]}-{letters[4:]}"
