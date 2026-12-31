"""Recovery codes: 10 single-use codes of 16 base32 characters (80 bits), shown once (C-6.1, P2-10)."""

import base64
import re
import secrets

COUNT = 10
_ALLOWED = re.compile(r"^[A-Z2-7]{16}$")


def generate() -> list[str]:
    return [base64.b32encode(secrets.token_bytes(10)).decode() for _ in range(COUNT)]


def display(code: str) -> str:
    return "-".join(code[i : i + 4] for i in range(0, 16, 4))


def normalise(entered: str) -> str | None:
    code = entered.replace("-", "").replace(" ", "").upper()
    return code if _ALLOWED.fullmatch(code) else None
