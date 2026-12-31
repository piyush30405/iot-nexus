"""Organisation profile and membership management (FR-ORG-001..005, AUTHZ_MODEL §4).

Escalation rules, all evaluated on permission sets (C-14.4):
1. role changes need `member.update_role`; status changes need `member.deactivate`;
2. nobody assigns a role whose permissions exceed their own;
3. no API path to `is_platform_admin` (the column is not even writable by the app role);
4. the last active holder of `member.update_role` cannot be demoted or deactivated (409 `last_admin`),
   checked under row locks so concurrent changes cannot both pass;
5. users cannot change their own role except to step down, and cannot deactivate themselves;
6. effects apply on the next request; deactivation revokes the user's sessions;
plus D-29: promoting a user without MFA to an admin role e-mails them a single-use enrolment link.
"""

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from iotnexus.audit.writer import AuditEvent, record
from iotnexus.clock import Clock
from iotnexus.db.tenancy import tenant_transaction
from iotnexus.errors import Conflict, LastAdmin, NotFound, PermissionDenied, ValidationFailed, VersionMismatch
from iotnexus.identity import sessions
from iotnexus.orgs.context import TenantContext, require
from iotnexus.orgs.policy import (
    ROLES,
    Permission,
    can_grant,
    is_admin_permission_set,
    is_known_role,
    permissions_for,
    same_role,
)


@dataclass(frozen=True)
class Org:
    id: uuid.UUID
    name: str
    slug: str
    status: str
    version: int


@dataclass(frozen=True)
class Member:
    membership_id: uuid.UUID
    user_id: uuid.UUID
    email: str
    display_name: str
    role: str
    status: str
    created_at: datetime
    version: int


_MEMBER_COLUMNS = "m.id, m.user_id, u.email, u.display_name, m.role, m.status, m.created_at, m.version"


AfterCommit = Callable[[], Awaitable[None]]
AdminHook = Callable[[AsyncConnection, uuid.UUID], Awaitable[AfterCommit | None]]


@dataclass(frozen=True)
class Actor:
    ctx: TenantContext
    request_id: str
    ip: str | None

    def event(self, action: str, **kw: Any) -> AuditEvent:
        return AuditEvent(
            action=action,
            actor_type="user",
            actor_id=self.ctx.user_id,
            organization_id=self.ctx.org_id,
            request_id=self.request_id,
            ip=self.ip,
            **kw,
        )


class OrgService:
    def __init__(
        self, engine: AsyncEngine, clock: Clock, on_admin_without_mfa: AdminHook | None = None
    ) -> None:
        self.engine = engine
        self.clock = clock
        # D-29: for a newly promoted admin without MFA, issue an enrolment token inside the transaction and
        # return an action that e-mails it after commit (A-1). Wired by the api layer.
        self.on_admin_without_mfa = on_admin_without_mfa

    async def get(self, actor: Actor) -> Org:
        require(actor.ctx, Permission.ORG_READ)
        async with tenant_transaction(self.engine, actor.ctx.org_id) as conn:
            row = (
                await conn.execute(
                    text("SELECT id, name, slug, status, version FROM organizations WHERE id = :o"),
                    {"o": actor.ctx.org_id},
                )
            ).one_or_none()
        if row is None:
            raise NotFound()
        return Org(*row)

    async def update(self, actor: Actor, name: str, if_match: int) -> Org:
        require(actor.ctx, Permission.ORG_UPDATE)
        async with tenant_transaction(self.engine, actor.ctx.org_id) as conn:
            row = (
                await conn.execute(
                    text(
                        "UPDATE organizations SET name = :n, version = version + 1, updated_at = :now "
                        "WHERE id = :o AND version = :v RETURNING id, name, slug, status, version"
                    ),
                    {"n": name, "now": self.clock.now(), "o": actor.ctx.org_id, "v": if_match},
                )
            ).one_or_none()
            if row is None:
                raise VersionMismatch()
            await record(
                conn,
                actor.event(
                    "org.updated",
                    target_type="organization",
                    target_id=actor.ctx.org_id,
                    details={"fields": ["name"]},
                ),
            )
        return Org(*row)

    async def list_members(self, actor: Actor, limit: int, after: uuid.UUID | None) -> list[Member]:
        require(actor.ctx, Permission.MEMBER_READ)
        async with tenant_transaction(self.engine, actor.ctx.org_id) as conn:
            rows = await conn.execute(
                text(
                    f"SELECT {_MEMBER_COLUMNS} FROM memberships m JOIN users u ON u.id = m.user_id "  # noqa: S608
                    "WHERE m.organization_id = :o AND (CAST(:after AS uuid) IS NULL OR m.id > :after) "
                    "ORDER BY m.id LIMIT :lim"
                ),
                {"o": actor.ctx.org_id, "after": after, "lim": limit},
            )
            return [Member(*r) for r in rows]

    async def _member(self, conn: AsyncConnection, org_id: uuid.UUID, membership_id: uuid.UUID) -> Member:
        row = (
            await conn.execute(
                text(
                    f"SELECT {_MEMBER_COLUMNS} FROM memberships m JOIN users u ON u.id = m.user_id "  # noqa: S608
                    "WHERE m.organization_id = :o AND m.id = :m FOR UPDATE OF m"
                ),
                {"o": org_id, "m": membership_id},
            )
        ).one_or_none()
        if row is None:
            raise NotFound()
        return Member(*row)

    async def _active_admin_ids(self, conn: AsyncConnection, org_id: uuid.UUID) -> set[uuid.UUID]:
        admin_roles = [r for r in ROLES if is_admin_permission_set(permissions_for(r))]
        rows = await conn.execute(
            text(
                "SELECT id FROM memberships WHERE organization_id = :o AND status = 'active' "
                "AND role = ANY(:roles) ORDER BY id FOR UPDATE"
            ),
            {"o": org_id, "roles": admin_roles},
        )
        return {r.id for r in rows}

    async def update_member(
        self, actor: Actor, membership_id: uuid.UUID, if_match: int, role: str | None, status: str | None
    ) -> Member:
        ctx = actor.ctx
        if (role is None) == (status is None):
            raise ValidationFailed("Change either the role or the status.")
        if role is not None:
            require(ctx, Permission.MEMBER_UPDATE_ROLE)
            if not is_known_role(role):
                raise ValidationFailed(details=[("role", "unknown")])
            if not can_grant(ctx.permissions, role):  # rule 2
                raise PermissionDenied()
        if status is not None:
            require(ctx, Permission.MEMBER_DEACTIVATE)
            if status not in ("active", "deactivated"):
                raise ValidationFailed(details=[("status", "unknown")])

        after_commit: AfterCommit | None = None
        async with tenant_transaction(self.engine, ctx.org_id) as conn:
            admins = await self._active_admin_ids(conn, ctx.org_id)  # locks admin rows first (rule 4)
            member = await self._member(conn, ctx.org_id, membership_id)
            if member.version != if_match:
                raise VersionMismatch()
            self_change = member.user_id == ctx.user_id
            was_admin = member.membership_id in admins
            if role is not None:
                new_perms = permissions_for(role)
                if self_change and not new_perms < permissions_for(member.role):  # rule 5: step down only
                    raise PermissionDenied("You cannot raise or keep your own role this way.")
                loses_admin = was_admin and not is_admin_permission_set(new_perms)
                if same_role(role, member.role):
                    raise Conflict("The member already has this role.")
            else:
                if self_change:
                    raise PermissionDenied("You cannot deactivate your own membership.")
                loses_admin = was_admin and status == "deactivated"
                if status == member.status:
                    raise Conflict("The member already has this status.")
            if loses_admin and admins == {member.membership_id}:
                raise LastAdmin()

            now = self.clock.now()
            if role is not None:
                await conn.execute(
                    text(
                        "UPDATE memberships SET role = :r, version = version + 1, updated_at = :now "
                        "WHERE id = :m"
                    ),
                    {"r": role, "now": now, "m": membership_id},
                )
                await record(
                    conn,
                    actor.event(
                        "member.role_changed",
                        target_type="membership",
                        target_id=membership_id,
                        details={"from": member.role, "to": role},
                    ),
                )
                gains_admin = not was_admin and is_admin_permission_set(permissions_for(role))
                if gains_admin and member.status == "active" and self.on_admin_without_mfa is not None:
                    after_commit = await self.on_admin_without_mfa(conn, member.user_id)
            else:
                await conn.execute(
                    text(
                        "UPDATE memberships SET status = :s, version = version + 1, updated_at = :now "
                        "WHERE id = :m"
                    ),
                    {"s": status, "now": now, "m": membership_id},
                )
                revoked = 0
                if status == "deactivated":
                    revoked = await sessions.revoke_all(conn, member.user_id)  # ADR-0006
                await record(
                    conn,
                    actor.event(
                        "member.deactivated" if status == "deactivated" else "member.reactivated",
                        target_type="membership",
                        target_id=membership_id,
                        details={"sessions_revoked": revoked},
                    ),
                )
            updated = await self._member(conn, ctx.org_id, membership_id)
        if after_commit is not None:
            await after_commit()
        return updated
