"""TOTP (RFC 6238: HMAC-SHA-1, 6 digits, 30 s steps, ±1 step tolerance), stdlib only (C-6.1).

`match_step` returns the time step a code belongs to; the caller enforces replay protection by accepting
only steps greater than the last one used (P2-3). Verified against the RFC 6238 Appendix B test vectors.
"""

import base64
import hmac
import secrets
import struct
from datetime import datetime
from urllib.parse import quote, urlencode

import segno

DIGITS = 6
PERIOD_S = 30
SECRET_BYTES = 20
WINDOW = 1  # accept the previous and next step for clock drift


def new_secret() -> bytes:
    return secrets.token_bytes(SECRET_BYTES)


def step_of(now: datetime) -> int:
    return int(now.timestamp()) // PERIOD_S


def hotp(secret: bytes, counter: int, digits: int = DIGITS, digest: str = "sha1") -> str:
    mac = hmac.new(secret, struct.pack(">Q", counter), digest).digest()
    offset = mac[-1] & 0x0F
    code = (struct.unpack(">I", mac[offset : offset + 4])[0] & 0x7FFFFFFF) % 10**digits
    return f"{code:0{digits}d}"


def match_step(secret: bytes, code: str, now: datetime) -> int | None:
    if len(code) != DIGITS or not code.isdigit():
        return None
    current = step_of(now)
    matched = None
    for step in range(current - WINDOW, current + WINDOW + 1):
        if hmac.compare_digest(hotp(secret, step), code):  # check every candidate: constant work
            matched = step
    return matched


def b32(secret: bytes) -> str:
    return base64.b32encode(secret).decode().rstrip("=")


def otpauth_uri(secret: bytes, account: str, issuer: str = "IoT Nexus") -> str:
    label = quote(f"{issuer}:{account}")
    query = urlencode(
        {"secret": b32(secret), "issuer": issuer, "algorithm": "SHA1", "digits": DIGITS, "period": PERIOD_S}
    )
    return f"otpauth://totp/{label}?{query}"


def qr_svg(uri: str) -> str:
    """Inline SVG (no external resources), rendered server-side by segno (D-32)."""
    return str(segno.make(uri, error="m").svg_inline(scale=4, border=2))
