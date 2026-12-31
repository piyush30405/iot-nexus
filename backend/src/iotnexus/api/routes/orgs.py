"""`/api/v1/orgs/{org_id}` profile and members (AUTHZ_MODEL §2.1, FR-ORG-001..004)."""

import base64
import binascii
import re
import uuid
from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Response

from iotnexus.api.deps import Services, services
from iotnexus.api.tenancy import tenant
from iotnexus.errors import ValidationFailed
from iotnexus.orgs.policy import Permission as P
from iotnexus.orgs.schemas import MemberPage, MemberUpdate, MemberView, OrgUpdate, OrgView
from iotnexus.orgs.service import Actor

router = APIRouter(prefix="/api/v1/orgs/{org_id}", tags=["organisation"])
ServicesDep = Annotated[Services, Depends(services)]
_IF_MATCH = re.compile(r'^(?:W/)?"?([0-9]{1,9})"?$')


def parse_if_match(value: str | None) -> int:
    match = _IF_MATCH.fullmatch((value or "").strip())
    if not match:
        raise ValidationFailed(
            "If-Match with the current version is required.", details=[("If-Match", "missing")]
        )
    return int(match.group(1))


def encode_cursor(value: uuid.UUID) -> str:
    return base64.urlsafe_b64encode(value.bytes).decode().rstrip("=")


def decode_cursor(cursor: str | None) -> uuid.UUID | None:
    if not cursor:
        return None
    try:
        return uuid.UUID(bytes=base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))
    except (binascii.Error, ValueError):
        raise ValidationFailed(details=[("cursor", "invalid")]) from None


@router.get("")
async def get_org(
    actor: Annotated[Actor, Depends(tenant(P.ORG_READ))], svc: ServicesDep, response: Response
) -> OrgView:
    org = await svc.orgs.get(actor)
    response.headers["ETag"] = f'"{org.version}"'
    return OrgView(**asdict(org))


@router.patch("")
async def update_org(
    body: OrgUpdate,
    actor: Annotated[Actor, Depends(tenant(P.ORG_UPDATE))],
    svc: ServicesDep,
    response: Response,
    if_match: Annotated[str | None, Header(alias="If-Match")] = None,
) -> OrgView:
    org = await svc.orgs.update(actor, body.name, parse_if_match(if_match))
    response.headers["ETag"] = f'"{org.version}"'
    return OrgView(**asdict(org))


@router.get("/members")
async def list_members(
    actor: Annotated[Actor, Depends(tenant(P.MEMBER_READ))],
    svc: ServicesDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    cursor: Annotated[str | None, Query(max_length=40)] = None,
) -> MemberPage:
    members = await svc.orgs.list_members(actor, limit + 1, decode_cursor(cursor))
    page, more = members[:limit], len(members) > limit
    return MemberPage(
        items=[MemberView(**asdict(m)) for m in page],
        next_cursor=encode_cursor(page[-1].membership_id) if more and page else None,
    )


@router.patch("/members/{membership_id}")
async def update_member(
    membership_id: uuid.UUID,
    body: MemberUpdate,
    actor: Annotated[Actor, Depends(tenant(P.MEMBER_UPDATE_ROLE, P.MEMBER_DEACTIVATE))],
    svc: ServicesDep,
    response: Response,
    if_match: Annotated[str | None, Header(alias="If-Match")] = None,
) -> MemberView:
    member = await svc.orgs.update_member(
        actor, membership_id, parse_if_match(if_match), body.role, body.status
    )
    response.headers["ETag"] = f'"{member.version}"'
    return MemberView(**asdict(member))
