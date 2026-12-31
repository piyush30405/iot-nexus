"""Platform operations (AUTHZ_MODEL §3): org list/create/suspend and the first org-admin invitation.

Uses the BYPASSRLS pool (ADR-0005), which only this package can reach (import-linter, P2-6). It reads
org metadata and membership counts only: never devices, telemetry, incidents or audit details (D-8).
Every action is audited in the same transaction. Callers must be MFA-verified platform admins.
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncEngine

from iotnexus.audit.writer import AuditEvent, record
from iotnexus.clock import Clock
from iotnexus.errors import Conflict, NotFound, VersionMismatch
from iotnexus.identity import tokens, users
from iotnexus.mail import Mailer

INVITATION_VALIDITY = timedelta(hours=72)


@dataclass(frozen=True)
class OrgSummary:
    id: uuid.UUID
    name: str
    slug: str
    status: str
    created_at: datetime
    active_members: int
    version: int


@dataclass(frozen=True)
class PlatformActor:
    user_id: uuid.UUID
    request_id: str
    ip: str | None

    def event(self, action: str, org_id: uuid.UUID | None, **kw: object) -> AuditEvent:
        return AuditEvent(
            action=action,
            actor_type="user",
            actor_id=self.user_id,
            organization_id=org_id,
            request_id=self.request_id,
            ip=self.ip,
            **kw,  # type: ignore[arg-type]
        )


_SUMMARY = text(
    """
    SELECT o.id, o.name, o.slug, o.status, o.created_at,
           (SELECT count(*) FROM memberships m WHERE m.organization_id = o.id AND m.status = 'active'),
           o.version
    FROM organizations o
    WHERE (CAST(:id AS uuid) IS NULL OR o.id = :id)
    ORDER BY o.created_at, o.id
    LIMIT 500
    """
)


class PlatformService:
    def __init__(
        self, engine_factory: Callable[[], AsyncEngine], clock: Clock, mailer: Mailer, public_origin: str
    ) -> None:
        self._factory = engine_factory  # created lazily, on the first platform request only
        self._engine: AsyncEngine | None = None
        self.clock, self.mailer, self.origin = clock, mailer, public_origin

    @property
    def engine(self) -> AsyncEngine:
        if self._engine is None:
            self._engine = self._factory()
        return self._engine

    async def dispose(self) -> None:
        if self._engine is not None:
            await self._engine.dispose()

    async def list_orgs(self) -> list[OrgSummary]:
        async with self.engine.begin() as conn:
            return [OrgSummary(*r) for r in await conn.execute(_SUMMARY, {"id": None})]

    async def create_org(self, actor: PlatformActor, name: str, slug: str) -> OrgSummary:
        try:
            async with self.engine.begin() as conn:
                org_id = (
                    await conn.execute(
                        text("INSERT INTO organizations (name, slug) VALUES (:n, :s) RETURNING id"),
                        {"n": name, "s": slug},
                    )
                ).scalar_one()
                await record(
                    conn, actor.event("org.created", org_id, target_type="organization", target_id=org_id)
                )
                row = (await conn.execute(_SUMMARY, {"id": org_id})).one()
        except IntegrityError:
            raise Conflict("An organisation with this slug already exists.") from None
        return OrgSummary(*row)

    async def set_status(
        self, actor: PlatformActor, org_id: uuid.UUID, status: str, if_match: int
    ) -> OrgSummary:
        async with self.engine.begin() as conn:
            current = (
                await conn.execute(
                    text("SELECT status, version FROM organizations WHERE id = :o FOR UPDATE"), {"o": org_id}
                )
            ).one_or_none()
            if current is None:
                raise NotFound()
            if current.version != if_match:
                raise VersionMismatch()
            if current.status == status:
                raise Conflict("The organisation already has this status.")
            await conn.execute(
                text(
                    "UPDATE organizations SET status = :s, version = version + 1, updated_at = :now "
                    "WHERE id = :o"
                ),
                {"s": status, "now": self.clock.now(), "o": org_id},
            )
            action = "org.suspended" if status == "suspended" else "org.reactivated"
            await record(conn, actor.event(action, org_id, target_type="organization", target_id=org_id))
            return OrgSummary(*(await conn.execute(_SUMMARY, {"id": org_id})).one())

    async def invite_admin(self, actor: PlatformActor, org_id: uuid.UUID, email: str) -> uuid.UUID:
        """AUTHZ §3 `platform.org.invite_admin`: the org's admin invitation (accepted like any other)."""
        email = users.normalise_email(email)
        token, token_hash = tokens.new_token()
        now = self.clock.now()
        try:
            async with self.engine.begin() as conn:
                org = (
                    await conn.execute(
                        text("SELECT name, status FROM organizations WHERE id = :o"), {"o": org_id}
                    )
                ).one_or_none()
                if org is None:
                    raise NotFound()
                if org.status != "active":
                    raise Conflict("The organisation is suspended.")
                member = (
                    await conn.execute(
                        text(
                            "SELECT 1 FROM memberships m JOIN users u ON u.id = m.user_id "
                            "WHERE m.organization_id = :o AND u.email = :e AND m.status = 'active'"
                        ),
                        {"o": org_id, "e": email},
                    )
                ).first()
                if member:
                    raise Conflict("This person is already a member.")
                invitation_id: uuid.UUID = (
                    await conn.execute(
                        text(
                            "INSERT INTO invitations (organization_id, email, role, token_hash, invited_by, "
                            "expires_at) VALUES (:o, :e, 'org_admin', :h, :u, :exp) RETURNING id"
                        ),
                        {
                            "o": org_id,
                            "e": email,
                            "h": token_hash,
                            "u": actor.user_id,
                            "exp": now + INVITATION_VALIDITY,
                        },
                    )
                ).scalar_one()
                await record(
                    conn,
                    actor.event(
                        "member.invited",
                        org_id,
                        target_type="invitation",
                        target_id=invitation_id,
                        details={"role": "org_admin", "by": "platform"},
                    ),
                )
        except IntegrityError:
            raise Conflict("An invitation for this e-mail is already open.") from None
        ok = await self.mailer.send(
            email,
            f"IoT Nexus: you are invited to administer {org.name}",
            f"You have been invited to administer {org.name} on IoT Nexus.\nAccept within 72 hours:\n"
            f"{self.origin}/invite#token={token}\n",
            template="invitation",
        )
        async with self.engine.begin() as conn:
            await conn.execute(
                text("UPDATE invitations SET delivery_status = :s WHERE id = :i"),
                {"s": "sent" if ok else "failed", "i": invitation_id},
            )
        return invitation_id
