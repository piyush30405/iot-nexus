"""Invitations: org-side management (AUTHZ §2.1) and the public preview/accept flow (AUTHZ §2.4).

The token travels only in request bodies (never in a URL path or query), so it cannot land in access logs.
"""

import uuid
from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status

from iotnexus.api.deps import Services, current_principal, request_meta, require_origin, services
from iotnexus.api.security import SESSION_COOKIE, csrf_token, set_session_cookies
from iotnexus.api.tenancy import tenant
from iotnexus.identity.service import Principal, RequestMeta
from iotnexus.orgs.invitation_schemas import (
    AcceptedView,
    AcceptRequest,
    InvitationCreate,
    InvitationView,
    PreviewView,
    TokenRequest,
)
from iotnexus.orgs.policy import Permission as P
from iotnexus.orgs.service import Actor

org_router = APIRouter(prefix="/api/v1/orgs/{org_id}/invitations", tags=["invitations"])
public_router = APIRouter(prefix="/api/v1/invitations", tags=["invitations"])
ServicesDep = Annotated[Services, Depends(services)]
MetaDep = Annotated[RequestMeta, Depends(request_meta)]


@org_router.get("")
async def list_invitations(
    actor: Annotated[Actor, Depends(tenant(P.MEMBER_INVITE))], svc: ServicesDep
) -> list[InvitationView]:
    return [InvitationView(**asdict(i)) for i in await svc.invitations.list(actor)]


@org_router.post("", status_code=status.HTTP_201_CREATED)
async def create_invitation(
    body: InvitationCreate, actor: Annotated[Actor, Depends(tenant(P.MEMBER_INVITE))], svc: ServicesDep
) -> InvitationView:
    return InvitationView(**asdict(await svc.invitations.create(actor, body.email, body.role)))


@org_router.delete("/{invitation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_invitation(
    invitation_id: uuid.UUID, actor: Annotated[Actor, Depends(tenant(P.INVITATION_REVOKE))], svc: ServicesDep
) -> None:
    await svc.invitations.revoke(actor, invitation_id)


@org_router.post("/{invitation_id}/resend")
async def resend_invitation(
    invitation_id: uuid.UUID, actor: Annotated[Actor, Depends(tenant(P.MEMBER_INVITE))], svc: ServicesDep
) -> InvitationView:
    return InvitationView(**asdict(await svc.invitations.resend(actor, invitation_id)))


async def optional_principal(request: Request) -> Principal | None:
    """Signed-in callers are authenticated fully (CSRF, MFA gate); anonymous callers are allowed."""
    if not request.cookies.get(SESSION_COOKIE):
        return None
    principal = await current_principal(request)
    await services(request).mfa.gate(principal)
    return principal


@public_router.post("/preview", dependencies=[Depends(require_origin)])
async def preview(body: TokenRequest, svc: ServicesDep, meta: MetaDep, response: Response) -> PreviewView:
    response.headers["Cache-Control"] = "no-store"
    return PreviewView(**asdict(await svc.invitations.preview(body.token, meta)))


@public_router.post("/accept", dependencies=[Depends(require_origin)])
async def accept(
    body: AcceptRequest,
    svc: ServicesDep,
    meta: MetaDep,
    response: Response,
    principal: Annotated[Principal | None, Depends(optional_principal)],
) -> AcceptedView:
    result = await svc.invitations.accept(body.token, meta, principal, body.display_name, body.password)
    if result.session_token:
        new = await svc.identity.authenticate(result.session_token)
        set_session_cookies(response, result.session_token, csrf_token(svc.session_key, new.session.id))
    response.headers["Cache-Control"] = "no-store"
    return AcceptedView(
        organization_id=result.organization_id,
        signed_in=result.session_token is not None or principal is not None,
        enrollment_token=result.enrollment_token,
    )
