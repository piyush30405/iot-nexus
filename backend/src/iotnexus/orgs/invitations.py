"""Invitations (ADR-0006 onboarding, FR-ORG-003, T-ORG-003, D-29, D-33; conditions P2-1, P2-2, P2-11).

- Tokens: 32 random bytes, stored only as SHA-256, valid 72 h, single use (conditional UPDATE), revocable,
  bound to one e-mail. Never returned by any API and never logged; delivered only by e-mail, in the URL
  fragment of the link so it never reaches server or proxy logs.
- The inviter may only grant a role whose permission set is a subset of their own (AUTHZ §4.2).
- Accepting: a new e-mail creates the account; an existing account must be signed in as that e-mail (the
  token alone never attaches a membership to someone's account). Admin roles also get a single-use
  enrolment token: the invitation proved e-mail possession, so it is the MFA enrolment proof (D-29).
- Preview/accept are public and throttled per token and per IP (ADR-0015); every invalid case answers 404.
"""

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from iotnexus.audit.writer import AuditEvent, record
from iotnexus.clock import Clock
from iotnexus.db.tenancy import tenant_transaction
from iotnexus.errors import Conflict, NotAuthenticated, NotFound, PermissionDenied, ValidationFailed
from iotnexus.identity import sessions, tokens, users
from iotnexus.identity.passwords import Passwords
from iotnexus.identity.service import Principal, RequestMeta
from iotnexus.identity.throttle import Throttle
from iotnexus.mail import Mailer
from iotnexus.orgs.context import require
from iotnexus.orgs.policy import Permission, can_grant, is_admin_permission_set, permissions_for
from iotnexus.orgs.service import Actor

VALIDITY = timedelta(hours=72)

# Issues a single-use MFA enrolment token for a user inside the caller's transaction (wired by api layer).
EnrollmentIssuer = Callable[[AsyncConnection, uuid.UUID], Awaitable[str]]
MfaEnrolledCheck = Callable[[AsyncConnection, uuid.UUID], Awaitable[bool]]


@dataclass(frozen=True)
class Invitation:
    id: uuid.UUID
    email: str
    role: str
    invited_by: uuid.UUID
    created_at: datetime
    expires_at: datetime
    accepted_at: datetime | None
    revoked_at: datetime | None
    delivery_status: str


@dataclass(frozen=True)
class Preview:
    organization_name: str
    role: str
    account_exists: bool


@dataclass(frozen=True)
class Accepted:
    organization_id: uuid.UUID
    session_token: str | None  # set when a new account was created (signed in immediately)
    enrollment_token: str | None  # set for admin roles without MFA (D-29)


@dataclass(frozen=True)
class _Lookup:
    invitation_id: uuid.UUID
    organization_id: uuid.UUID
    organization_name: str
    organization_status: str
    email: str
    role: str
    expires_at: datetime
    accepted_at: datetime | None
    revoked_at: datetime | None


_COLUMNS = "id, email, role, invited_by, created_at, expires_at, accepted_at, revoked_at, delivery_status"

# Fixed column list interpolated once at import time; no input ever reaches these strings.
_INSERT = text(
    "INSERT INTO invitations (organization_id, email, role, token_hash, invited_by, expires_at) "  # noqa: S608
    f"VALUES (:o, :e, :r, :h, :u, :exp) RETURNING {_COLUMNS}"
)
_RESEND = text(
    "UPDATE invitations SET token_hash = :h, expires_at = :exp, delivery_status = 'pending' "  # noqa: S608
    "WHERE organization_id = :o AND id = :i AND accepted_at IS NULL AND revoked_at IS NULL "
    f"RETURNING {_COLUMNS}"
)


def _invitation(row: Any, delivery_status: str) -> Invitation:
    return Invitation(
        id=row.id,
        email=row.email,
        role=row.role,
        invited_by=row.invited_by,
        created_at=row.created_at,
        expires_at=row.expires_at,
        accepted_at=row.accepted_at,
        revoked_at=row.revoked_at,
        delivery_status=delivery_status,
    )


class InvitationService:
    def __init__(
        self,
        engine: AsyncEngine,
        clock: Clock,
        mailer: Mailer,
        public_origin: str,
        throttle: Throttle,
        passwords: Passwords,
        issue_enrollment: EnrollmentIssuer,
        mfa_enrolled: MfaEnrolledCheck,
    ) -> None:
        self.engine, self.clock, self.mailer, self.origin = engine, clock, mailer, public_origin
        self.throttle, self.passwords = throttle, passwords
        self.issue_enrollment, self.mfa_enrolled = issue_enrollment, mfa_enrolled

    # ---------- org admin side ----------

    async def _deliver(
        self, org_id: uuid.UUID, invitation_id: uuid.UUID, email: str, org_name: str, token: str
    ) -> str:
        link = f"{self.origin}/invite#token={token}"
        ok = await self.mailer.send(
            email,
            f"IoT Nexus: invitation to {org_name}",
            f"You have been invited to join {org_name} on IoT Nexus.\nAccept within 72 hours:\n{link}\n",
            template="invitation",
        )
        status = "sent" if ok else "failed"
        async with tenant_transaction(self.engine, org_id) as conn:
            await conn.execute(
                text("UPDATE invitations SET delivery_status = :s WHERE id = :i"),
                {"s": status, "i": invitation_id},
            )
        return status

    async def create(self, actor: Actor, email: str, role: str) -> Invitation:
        ctx = actor.ctx
        require(ctx, Permission.MEMBER_INVITE)
        if not can_grant(ctx.permissions, role):
            raise PermissionDenied()
        email = users.normalise_email(email)
        token, token_hash = tokens.new_token()
        now = self.clock.now()
        async with tenant_transaction(self.engine, ctx.org_id) as conn:
            member = (
                await conn.execute(
                    text(
                        "SELECT 1 FROM memberships m JOIN users u ON u.id = m.user_id "
                        "WHERE m.organization_id = :o AND u.email = :e AND m.status = 'active'"
                    ),
                    {"o": ctx.org_id, "e": email},
                )
            ).first()
            if member:
                raise Conflict("This person is already a member.")
            # An expired open invitation would block a new one (one open invitation per e-mail): retire it.
            await conn.execute(
                text(
                    "UPDATE invitations SET revoked_at = :now WHERE organization_id = :o AND email = :e "
                    "AND accepted_at IS NULL AND revoked_at IS NULL AND expires_at <= :now"
                ),
                {"now": now, "o": ctx.org_id, "e": email},
            )
            open_one = (
                await conn.execute(
                    text(
                        "SELECT 1 FROM invitations WHERE organization_id = :o AND email = :e "
                        "AND accepted_at IS NULL AND revoked_at IS NULL"
                    ),
                    {"o": ctx.org_id, "e": email},
                )
            ).first()
            if open_one:
                raise Conflict("An invitation for this e-mail is already open. Re-send or revoke it.")
            row = (
                await conn.execute(
                    _INSERT,
                    {
                        "o": ctx.org_id,
                        "e": email,
                        "r": role,
                        "h": token_hash,
                        "u": ctx.user_id,
                        "exp": now + VALIDITY,
                    },
                )
            ).one()
            org_name = (
                await conn.execute(text("SELECT name FROM organizations WHERE id = :o"), {"o": ctx.org_id})
            ).scalar_one()
            await record(
                conn,
                actor.event(
                    "member.invited", target_type="invitation", target_id=row.id, details={"role": role}
                ),
            )
        status = await self._deliver(ctx.org_id, row.id, email, org_name, token)
        return _invitation(row, status)

    async def list(self, actor: Actor) -> list[Invitation]:
        require(actor.ctx, Permission.MEMBER_INVITE)
        async with tenant_transaction(self.engine, actor.ctx.org_id) as conn:
            rows = await conn.execute(
                text(
                    f"SELECT {_COLUMNS} FROM invitations WHERE organization_id = :o "  # noqa: S608
                    "ORDER BY created_at DESC, id DESC LIMIT 200"
                ),
                {"o": actor.ctx.org_id},
            )
            return [_invitation(r, r.delivery_status) for r in rows]

    async def revoke(self, actor: Actor, invitation_id: uuid.UUID) -> None:
        require(actor.ctx, Permission.INVITATION_REVOKE)
        async with tenant_transaction(self.engine, actor.ctx.org_id) as conn:
            result = await conn.execute(
                text(
                    "UPDATE invitations SET revoked_at = :now WHERE organization_id = :o AND id = :i "
                    "AND accepted_at IS NULL AND revoked_at IS NULL"
                ),
                {"now": self.clock.now(), "o": actor.ctx.org_id, "i": invitation_id},
            )
            if result.rowcount != 1:
                raise NotFound()
            await record(
                conn, actor.event("invitation.revoked", target_type="invitation", target_id=invitation_id)
            )

    async def resend(self, actor: Actor, invitation_id: uuid.UUID) -> Invitation:
        """A-1: re-sending issues a new token and a new 72 h window; the old link stops working."""
        ctx = actor.ctx
        require(ctx, Permission.MEMBER_INVITE)
        token, token_hash = tokens.new_token()
        now = self.clock.now()
        async with tenant_transaction(self.engine, ctx.org_id) as conn:
            row = (
                await conn.execute(
                    _RESEND,
                    {"h": token_hash, "exp": now + VALIDITY, "o": ctx.org_id, "i": invitation_id},
                )
            ).one_or_none()
            if row is None:
                raise NotFound()
            if not can_grant(ctx.permissions, row.role):
                raise PermissionDenied()
            org_name = (
                await conn.execute(text("SELECT name FROM organizations WHERE id = :o"), {"o": ctx.org_id})
            ).scalar_one()
            await record(
                conn, actor.event("member.invitation_resent", target_type="invitation", target_id=row.id)
            )
        status = await self._deliver(ctx.org_id, row.id, row.email, org_name, token)
        return _invitation(row, status)

    # ---------- public side ----------

    async def _lookup(self, token: str, meta: RequestMeta) -> _Lookup:
        token_hash = tokens.parse(token)
        keys = [self.throttle.key("invite", token_hash.hex() if token_hash else "malformed")]
        if meta.ip:
            keys.append(self.throttle.key("ip", meta.ip))
        await self.throttle.attempt(keys, self.clock.now())
        if token_hash is None:
            raise NotFound()
        async with self.engine.begin() as conn:
            row = (
                await conn.execute(
                    text(
                        "SELECT invitation_id, organization_id, organization_name, organization_status, "
                        "email, role, expires_at, accepted_at, revoked_at "
                        "FROM iotn_invitation_by_token_hash(:h)"
                    ),
                    {"h": token_hash},
                )
            ).one_or_none()
        found = _Lookup(*row) if row else None
        if (
            found is None
            or found.accepted_at is not None
            or found.revoked_at is not None
            or found.expires_at <= self.clock.now()
            or found.organization_status != "active"
        ):
            raise NotFound("This invitation is not valid. Ask for a new one.")
        return found

    async def preview(self, token: str, meta: RequestMeta) -> Preview:
        inv = await self._lookup(token, meta)
        async with self.engine.begin() as conn:
            exists = await users.by_email(conn, inv.email) is not None
        await self.throttle.succeeded(meta.ip, self.clock.now())
        return Preview(organization_name=inv.organization_name, role=inv.role, account_exists=exists)

    async def accept(
        self,
        token: str,
        meta: RequestMeta,
        principal: Principal | None,
        display_name: str | None,
        password: str | None,
    ) -> Accepted:
        inv = await self._lookup(token, meta)
        now = self.clock.now()
        session_token: str | None = None
        enrollment_token: str | None = None
        async with tenant_transaction(self.engine, inv.organization_id) as conn:
            existing = await users.by_email(conn, inv.email)
            if existing is not None:
                if principal is None:
                    raise NotAuthenticated("Sign in with the invited account to accept this invitation.")
                if principal.user_id != existing.id:
                    raise PermissionDenied("This invitation is for a different account.")
                user_id = existing.id
            else:
                if principal is not None:
                    raise PermissionDenied("This invitation is for a different account.")
                if not display_name or password is None:
                    raise ValidationFailed(details=[("display_name", "required"), ("password", "required")])
                self.passwords.check_policy(password, inv.email)
                user_id = await users.insert(conn, inv.email, display_name, self.passwords.hash(password))
            # Single use, race-safe: only one acceptance can flip accepted_at.
            claimed = await conn.execute(
                text(
                    "UPDATE invitations SET accepted_at = :now, accepted_user_id = :u WHERE id = :i "
                    "AND accepted_at IS NULL AND revoked_at IS NULL AND expires_at > :now"
                ),
                {"now": now, "u": user_id, "i": inv.invitation_id},
            )
            if claimed.rowcount != 1:
                raise NotFound("This invitation is not valid. Ask for a new one.")
            membership = (
                await conn.execute(
                    text("SELECT id, status FROM memberships WHERE organization_id = :o AND user_id = :u"),
                    {"o": inv.organization_id, "u": user_id},
                )
            ).one_or_none()
            if membership is None:
                membership_id = (
                    await conn.execute(
                        text(
                            "INSERT INTO memberships (organization_id, user_id, role) "
                            "VALUES (:o, :u, :r) RETURNING id"
                        ),
                        {"o": inv.organization_id, "u": user_id, "r": inv.role},
                    )
                ).scalar_one()
            elif membership.status == "active":
                raise Conflict("You are already a member of this organisation.")
            else:
                membership_id = membership.id
                await conn.execute(
                    text(
                        "UPDATE memberships SET status = 'active', role = :r, version = version + 1, "
                        "updated_at = :now WHERE id = :m"
                    ),
                    {"r": inv.role, "now": now, "m": membership_id},
                )
            if is_admin_permission_set(permissions_for(inv.role)) and not await self.mfa_enrolled(
                conn, user_id
            ):
                enrollment_token = await self.issue_enrollment(conn, user_id)  # D-29: invitation = proof
            if existing is None:
                session_token, _ = await sessions.create(conn, user_id, now, meta.ip, meta.user_agent)
            await record(
                conn,
                AuditEvent(
                    action="member.joined",
                    actor_type="user",
                    actor_id=user_id,
                    organization_id=inv.organization_id,
                    target_type="membership",
                    target_id=membership_id,
                    request_id=meta.request_id,
                    ip=meta.ip,
                    details={"role": inv.role, "new_account": existing is None},
                ),
            )
        await self.throttle.succeeded(meta.ip, now)
        return Accepted(inv.organization_id, session_token, enrollment_token)
