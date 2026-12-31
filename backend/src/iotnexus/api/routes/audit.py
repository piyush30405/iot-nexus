"""`GET /api/v1/orgs/{org_id}/audit-events` (FR-IAM-008, FR-ORG-005; `audit.read`)."""

import base64
import binascii
import json
import uuid
from dataclasses import asdict
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from iotnexus.api.deps import Services, services
from iotnexus.api.tenancy import tenant
from iotnexus.audit import reader
from iotnexus.errors import ValidationFailed
from iotnexus.orgs.policy import Permission as P
from iotnexus.orgs.service import Actor

router = APIRouter(prefix="/api/v1/orgs/{org_id}/audit-events", tags=["audit"])


class AuditView(BaseModel):
    id: uuid.UUID
    occurred_at: datetime
    actor_type: str
    actor_id: uuid.UUID | None
    action: str
    target_type: str | None
    target_id: uuid.UUID | None
    request_id: str | None
    ip: str | None
    details: dict[str, Any]


class AuditPage(BaseModel):
    items: list[AuditView]
    next_cursor: str | None


def _encode(row: reader.AuditRow) -> str:
    raw = json.dumps([row.occurred_at.isoformat(), str(row.id)]).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _decode(cursor: str | None) -> tuple[datetime, uuid.UUID] | None:
    if not cursor:
        return None
    try:
        at, ident = json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))
        return datetime.fromisoformat(at), uuid.UUID(ident)
    except (binascii.Error, ValueError, TypeError):
        raise ValidationFailed(details=[("cursor", "invalid")]) from None


@router.get("")
async def list_audit_events(
    actor: Annotated[Actor, Depends(tenant(P.AUDIT_READ))],
    svc: Annotated[Services, Depends(services)],
    actor_id: Annotated[uuid.UUID | None, Query(alias="actor")] = None,
    action: Annotated[str | None, Query(pattern=r"^[a-z_]+(\.[a-z_]+)+$", max_length=64)] = None,
    from_: Annotated[datetime | None, Query(alias="from")] = None,
    to: Annotated[datetime | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    cursor: Annotated[str | None, Query(max_length=200)] = None,
) -> AuditPage:
    if from_ and to and from_ >= to:
        raise ValidationFailed(details=[("from", "after_to")])
    rows = await reader.read(
        svc.identity.engine,
        actor.ctx.org_id,
        actor=actor_id,
        action=action,
        frm=from_,
        to=to,
        after=_decode(cursor),
        limit=limit + 1,
    )
    page = rows[:limit]
    return AuditPage(
        items=[AuditView(**asdict(r)) for r in page],
        next_cursor=_encode(page[-1]) if len(rows) > limit and page else None,
    )
