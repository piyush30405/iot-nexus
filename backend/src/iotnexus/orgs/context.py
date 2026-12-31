"""Trusted tenant context (ADR-0005 layer 1, FR-IAM-004, C-14.4).

Built only from an active membership of the authenticated user for the org in the URL. It carries the
resolved permission set, never the role, so services stay unaware of where permissions come from.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncConnection

from iotnexus.errors import NotFound, OrgSuspended, PermissionDenied
from iotnexus.orgs.memberships import membership_for
from iotnexus.orgs.policy import Permission, permissions_for


@dataclass(frozen=True)
class TenantContext:
    org_id: uuid.UUID
    user_id: uuid.UUID
    membership_id: uuid.UUID
    permissions: frozenset[Permission]


async def resolve(conn: AsyncConnection, user_id: uuid.UUID, org_id: uuid.UUID) -> TenantContext:
    """404 if the user has no active membership (other tenants are indistinguishable from nonexistent);
    403 `org_suspended` for members of a suspended org (A-2)."""
    membership = await membership_for(conn, user_id, org_id)
    if membership is None:
        raise NotFound()
    if membership.organization_status != "active":
        raise OrgSuspended()
    return TenantContext(org_id, user_id, membership.membership_id, permissions_for(membership.role))


def require(ctx: TenantContext, permission: Permission) -> None:
    """The only authorisation check services use (ADR-0014 C-14.4 rule 1)."""
    if permission not in ctx.permissions:
        raise PermissionDenied()
