"""Request dependencies: metadata, the authenticated principal, browser-boundary checks (ADR-0006)."""

import ipaddress
from dataclasses import dataclass

from fastapi import Request

from iotnexus.api.security import SESSION_COOKIE, UNSAFE_METHODS, check_csrf, check_origin, client_ip
from iotnexus.config import Settings
from iotnexus.identity.mfa import MfaService
from iotnexus.identity.service import IdentityService, Principal, RequestMeta
from iotnexus.mail import Mailer
from iotnexus.orgs.invitations import InvitationService
from iotnexus.orgs.service import OrgService


@dataclass(frozen=True)
class Services:
    settings: Settings
    identity: IdentityService
    mfa: MfaService
    orgs: OrgService
    invitations: InvitationService
    mailer: Mailer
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


async def authorized_principal(request: Request) -> Principal:
    """Every permissioned route: authenticated AND MFA complete (P2-1, I-4, AUTHZ §2.3).

    Only the self-service MFA and session endpoints (AUTHZ §2.2) use `current_principal` directly.
    """
    principal = await current_principal(request)
    await services(request).mfa.gate(principal)
    return principal
