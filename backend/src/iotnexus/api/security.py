"""Browser-boundary controls: client IP, Origin allowlist, session-bound CSRF tokens, cookies (TH-02, TH-03).

- Cookies: `__Host-iotn_session` (HttpOnly) and `__Host-iotn_csrf` (readable by the SPA), both
  `Secure; SameSite=Lax; Path=/` and without Domain, so no sibling host can set or read them.
- CSRF: the token is HMAC(IOTN_SESSION_KEY, session id). Unsafe requests must echo it in X-CSRF-Token;
  it is compared in constant time with the value derived from the *current* session (F-13).
- Origin: unsafe requests must carry Origin (or Referer) equal to IOTN_PUBLIC_ORIGIN.
- Client IP: the socket peer, unless the peer is a trusted proxy (IOTN_TRUSTED_PROXY_CIDRS), in which case
  the right-most untrusted X-Forwarded-For hop is used (F-10).
"""

import base64
import hashlib
import hmac
import ipaddress
import uuid
from urllib.parse import urlsplit

from fastapi import Request, Response

from iotnexus.errors import CsrfFailed, OriginNotAllowed

SESSION_COOKIE = "__Host-iotn_session"
CSRF_COOKIE = "__Host-iotn_csrf"
CSRF_HEADER = "x-csrf-token"
UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def csrf_token(session_key: bytes, session_id: uuid.UUID) -> str:
    mac = hmac.new(session_key, b"csrf:" + session_id.bytes, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac).decode().rstrip("=")


def check_csrf(request: Request, session_key: bytes, session_id: uuid.UUID) -> None:
    sent = request.headers.get(CSRF_HEADER, "")
    if not sent or not hmac.compare_digest(sent, csrf_token(session_key, session_id)):
        raise CsrfFailed()


def _origin_of(url: str) -> str | None:
    parts = urlsplit(url)
    if not parts.scheme or not parts.netloc:
        return None
    return f"{parts.scheme}://{parts.netloc}".lower()


def check_origin(request: Request, allowed_origin: str) -> None:
    sent = request.headers.get("origin") or _origin_of(request.headers.get("referer", "")) or ""
    if sent.lower().rstrip("/") != allowed_origin.lower().rstrip("/"):
        raise OriginNotAllowed()


def client_ip(request: Request, trusted: list[ipaddress.IPv4Network | ipaddress.IPv6Network]) -> str | None:
    peer = request.client.host if request.client else None
    try:
        peer_ip = ipaddress.ip_address(peer) if peer else None
    except ValueError:
        return None
    if peer_ip is None:
        return None
    if not any(peer_ip in net for net in trusted):
        return str(peer_ip)
    hops = [h.strip() for h in request.headers.get("x-forwarded-for", "").split(",") if h.strip()]
    for hop in reversed(hops):
        try:
            hop_ip = ipaddress.ip_address(hop)
        except ValueError:
            return str(peer_ip)  # malformed header: fall back to the proxy itself
        if not any(hop_ip in net for net in trusted):
            return str(hop_ip)
    return str(peer_ip)


def set_session_cookies(response: Response, token: str, csrf: str) -> None:
    response.set_cookie(SESSION_COOKIE, token, httponly=True, secure=True, samesite="lax", path="/")
    response.set_cookie(CSRF_COOKIE, csrf, httponly=False, secure=True, samesite="lax", path="/")


def clear_session_cookies(response: Response) -> None:
    for name in (SESSION_COOKIE, CSRF_COOKIE):
        response.delete_cookie(name, path="/", secure=True, httponly=name == SESSION_COOKIE, samesite="lax")
