"""Audit writer. Successful actions are recorded in the same transaction as the change; failures that
roll back (e.g. a rejected login) are recorded in their own short transaction (`record_detached`).

Never store secrets or payloads (AUTHZ_MODEL §6, P2-11): `details` keys that look secret are refused.
"""

import json
import re
import uuid
from dataclasses import dataclass, field
from typing import Any, Literal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

ActorType = Literal["user", "system", "device", "cli", "anonymous"]
_ACTION = re.compile(r"^[a-z_]+(\.[a-z_]+)+$")
_SECRET_KEY = re.compile(r"pass|secret|token|code|hash|key|otp|cookie", re.I)
MAX_DETAILS_BYTES = 2048

_INSERT = text(
    """
    INSERT INTO audit_events (organization_id, actor_type, actor_id, action, target_type, target_id,
                              request_id, ip, details)
    VALUES (:org, :actor_type, :actor_id, :action, :target_type, :target_id, :request_id,
            CAST(:ip AS inet), CAST(:details AS jsonb))
    """
)


class AuditDetailsRejected(ValueError):
    pass


@dataclass(frozen=True)
class AuditEvent:
    action: str
    actor_type: ActorType
    actor_id: uuid.UUID | None = None
    organization_id: uuid.UUID | None = None
    target_type: str | None = None
    target_id: uuid.UUID | None = None
    request_id: str | None = None
    ip: str | None = None
    details: dict[str, Any] = field(default_factory=dict)

    def params(self) -> dict[str, Any]:
        if not _ACTION.fullmatch(self.action):
            raise AuditDetailsRejected("invalid audit action")
        for key in self.details:
            if _SECRET_KEY.search(key):
                raise AuditDetailsRejected(f"audit detail key {key!r} may carry a secret")
        details = json.dumps(self.details, separators=(",", ":"), default=str)
        if len(details.encode()) > MAX_DETAILS_BYTES:
            raise AuditDetailsRejected("audit details too large")
        return {
            "org": self.organization_id,
            "actor_type": self.actor_type,
            "actor_id": self.actor_id,
            "action": self.action,
            "target_type": self.target_type,
            "target_id": self.target_id,
            "request_id": self.request_id,
            "ip": self.ip,
            "details": details,
        }


async def record(conn: AsyncConnection, event: AuditEvent) -> None:
    """Write inside the caller's transaction. Tenant events need that transaction's org context (RLS)."""
    await conn.execute(_INSERT, event.params())


async def record_detached(engine: AsyncEngine, event: AuditEvent) -> None:
    """Write an org-less event in its own transaction (D-28), e.g. after a failed login."""
    if event.organization_id is not None:
        raise AuditDetailsRejected("detached audit events are org-less; use record() in a tenant transaction")
    async with engine.begin() as conn:
        await conn.execute(_INSERT, event.params())
