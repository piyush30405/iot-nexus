"""Membership lookups that work before any org context exists (D-27 / S-1 definer functions, P2-4).

Callers pass the *authenticated session's* user id only; the functions return the minimum needed.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection


@dataclass(frozen=True)
class MembershipSummary:
    organization_id: uuid.UUID
    organization_name: str
    organization_status: str
    membership_id: uuid.UUID
    role: str


@dataclass(frozen=True)
class ActiveMembership:
    membership_id: uuid.UUID
    role: str
    organization_status: str


async def user_memberships(conn: AsyncConnection, user_id: uuid.UUID) -> list[MembershipSummary]:
    rows = await conn.execute(
        text(
            "SELECT organization_id, organization_name, organization_status, membership_id, role "
            "FROM iotn_user_memberships(:u)"
        ),
        {"u": user_id},
    )
    return [MembershipSummary(*r) for r in rows]


async def membership_for(
    conn: AsyncConnection, user_id: uuid.UUID, org_id: uuid.UUID
) -> ActiveMembership | None:
    row = (
        await conn.execute(
            text("SELECT membership_id, role, organization_status FROM iotn_membership_for(:u, :o)"),
            {"u": user_id, "o": org_id},
        )
    ).one_or_none()
    return ActiveMembership(*row) if row else None
