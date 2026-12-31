"""Org audit log reader (`audit.read`, AUTHZ §2.1). Tenant-scoped by RLS and an explicit filter; org-less
events are never visible here (D-28). Keyset pagination on (occurred_at, id), newest first."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from iotnexus.db.tenancy import tenant_transaction


@dataclass(frozen=True)
class AuditRow:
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


_QUERY = text(
    """
    SELECT id, occurred_at, actor_type, actor_id, action, target_type, target_id, request_id,
           host(ip) AS ip, details
    FROM audit_events
    WHERE organization_id = :org
      AND (CAST(:actor AS uuid) IS NULL OR actor_id = :actor)
      AND (CAST(:action AS text) IS NULL OR action = :action)
      AND (CAST(:frm AS timestamptz) IS NULL OR occurred_at >= :frm)
      AND (CAST(:to AS timestamptz) IS NULL OR occurred_at < :to)
      AND (CAST(:c_at AS timestamptz) IS NULL OR (occurred_at, id) < (:c_at, :c_id))
    ORDER BY occurred_at DESC, id DESC
    LIMIT :lim
    """
)


async def read(
    engine: AsyncEngine,
    org_id: uuid.UUID,
    *,
    actor: uuid.UUID | None,
    action: str | None,
    frm: datetime | None,
    to: datetime | None,
    after: tuple[datetime, uuid.UUID] | None,
    limit: int,
) -> list[AuditRow]:
    async with tenant_transaction(engine, org_id) as conn:
        rows = await conn.execute(
            _QUERY,
            {
                "org": org_id,
                "actor": actor,
                "action": action,
                "frm": frm,
                "to": to,
                "c_at": after[0] if after else None,
                "c_id": after[1] if after else None,
                "lim": limit,
            },
        )
        return [AuditRow(*r) for r in rows]
