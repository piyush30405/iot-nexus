"""`/api/v1/platform/*` (AUTHZ_MODEL §3). MFA-verified platform admins only; org metadata only (D-8)."""

import uuid
from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request, Response, status

from iotnexus.api.deps import authorized_principal, request_meta
from iotnexus.api.routes.orgs import parse_if_match
from iotnexus.errors import PermissionDenied
from iotnexus.identity.service import Principal
from iotnexus.ops.platform.schemas import (
    AdminInvite,
    AdminInviteView,
    OrgCreate,
    OrgStatusUpdate,
    OrgSummaryView,
)
from iotnexus.ops.platform.service import PlatformActor, PlatformService
from iotnexus.orgs.policy import Permission as P

router = APIRouter(prefix="/api/v1/platform", tags=["platform"])


def platform_service(request: Request) -> PlatformService:
    svc: PlatformService = request.app.state.platform
    return svc


PlatformDep = Annotated[PlatformService, Depends(platform_service)]


def platform(permission: P) -> object:
    async def dependency(
        request: Request, principal: Annotated[Principal, Depends(authorized_principal)]
    ) -> PlatformActor:
        if not principal.user.is_platform_admin:  # §3: only via the CLI-set flag, never via a role (§4.3)
            raise PermissionDenied()
        meta = request_meta(request)
        return PlatformActor(principal.user_id, meta.request_id, meta.ip)

    dependency.permissions = frozenset({permission})  # type: ignore[attr-defined]
    return dependency


@router.get("/orgs")
async def list_orgs(
    actor: Annotated[PlatformActor, Depends(platform(P.PLATFORM_ORG_LIST))], svc: PlatformDep
) -> list[OrgSummaryView]:
    return [OrgSummaryView(**asdict(o)) for o in await svc.list_orgs()]


@router.post("/orgs", status_code=status.HTTP_201_CREATED)
async def create_org(
    body: OrgCreate,
    actor: Annotated[PlatformActor, Depends(platform(P.PLATFORM_ORG_CREATE))],
    svc: PlatformDep,
) -> OrgSummaryView:
    return OrgSummaryView(**asdict(await svc.create_org(actor, body.name, body.slug)))


@router.patch("/orgs/{org_id}")
async def set_org_status(
    org_id: uuid.UUID,
    body: OrgStatusUpdate,
    actor: Annotated[PlatformActor, Depends(platform(P.PLATFORM_ORG_SUSPEND))],
    svc: PlatformDep,
    response: Response,
    if_match: Annotated[str | None, Header(alias="If-Match")] = None,
) -> OrgSummaryView:
    org = await svc.set_status(actor, org_id, body.status, parse_if_match(if_match))
    response.headers["ETag"] = f'"{org.version}"'
    return OrgSummaryView(**asdict(org))


@router.post("/orgs/{org_id}/admin-invitations", status_code=status.HTTP_201_CREATED)
async def invite_admin(
    org_id: uuid.UUID,
    body: AdminInvite,
    actor: Annotated[PlatformActor, Depends(platform(P.PLATFORM_ORG_INVITE_ADMIN))],
    svc: PlatformDep,
) -> AdminInviteView:
    return AdminInviteView(invitation_id=await svc.invite_admin(actor, org_id, body.email))


@router.get("/health")
async def platform_health(
    actor: Annotated[PlatformActor, Depends(platform(P.PLATFORM_HEALTH_READ))], request: Request
) -> dict[str, object]:
    """Component readiness only; no tenant payloads (AUTHZ §3). Outbox summaries arrive with Phase 4."""
    checks = await request.app.state.readiness()
    return {"checks": checks}
