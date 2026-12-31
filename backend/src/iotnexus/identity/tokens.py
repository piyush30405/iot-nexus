"""Opaque random tokens (sessions, invitations, enrolment links). Only SHA-256 digests are stored (TH-19)."""

import hashlib
import re
import secrets

TOKEN_BYTES = 32
_TOKEN = re.compile(r"^[A-Za-z0-9_-]{43}$")  # base64url of 32 bytes, no padding


def new_token() -> tuple[str, bytes]:
    token = secrets.token_urlsafe(TOKEN_BYTES)
    return token, digest(token)


def digest(token: str) -> bytes:
    return hashlib.sha256(token.encode("ascii")).digest()


def parse(token: str | None) -> bytes | None:
    """Digest of a well-formed token, or None. Malformed input never reaches the database."""
    if not token or not _TOKEN.fullmatch(token):
        return None
    return digest(token)
