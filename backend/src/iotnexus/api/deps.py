"""Request dependencies: metadata, the authenticated principal, browser-boundary checks (ADR-0006)."""

import ipaddress
from dataclasses import dataclass

from fastapi import Request

from iotnexus.api.security import SESSION_COOKIE, UNSAFE_METHODS, check_csrf, check_origin, client_ip
from iotnexus.config import Settings
from iotnexus.identity.service import IdentityService, Principal, RequestMeta


@dataclass(frozen=True)
class Services:
    settings: Settings
    identity: IdentityService
    session_key: bytes
    trusted_proxies: list[ipaddress.IPv4Network | ipaddress.IPv6Network]


def services(request: Request) -> Services:
    svc: Services = request.app.state.services
    return svc


def request_meta(request: Request) -> RequestMeta:
    svc = services(request)
    return RequestMeta(
        request_id=str(getattr(request.state, "request_id", "")),
        ip=client_ip(request, svc.trusted_proxies),
        user_agent=request.headers.get("user-agent"),
    )


def require_origin(request: Request) -> None:
    """Origin allowlist for unsafe methods, including unauthenticated ones such as login (TH-03)."""
    if request.method in UNSAFE_METHODS:
        check_origin(request, services(request).settings.public_origin)


async def current_principal(request: Request) -> Principal:
    """Authenticated caller; unsafe methods also need Origin and the session-bound CSRF token."""
    svc = services(request)
    principal = await svc.identity.authenticate(request.cookies.get(SESSION_COOKIE))
    if request.method in UNSAFE_METHODS:
        check_origin(request, svc.settings.public_origin)
        check_csrf(request, svc.session_key, principal.session.id)
    request.state.principal = principal
    return principal
