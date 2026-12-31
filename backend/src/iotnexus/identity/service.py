"""Identity service: login, logout, session resolution, re-authentication, password change (ADR-0006).

Rules carried here:
- Throttle first, in its own transaction, then verify (ADR-0015). Fail closed if the store is down.
- One generic error for unknown e-mail, wrong password and deactivated account; unknown e-mails still pay
  for an Argon2 verification (no enumeration by response or timing, FR-IAM-009).
- New session token on login; rotation on privilege changes; password change revokes every other session.
- Every security-relevant outcome is audited; secrets never reach logs or audit details (P2-11).
"""

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime

import structlog
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from iotnexus.audit.writer import AuditEvent, record, record_detached
from iotnexus.clock import Clock
from iotnexus.errors import (
    InvalidCredentials,
    LoginLocked,
    NotAuthenticated,
    NotFound,
    ReauthRequired,
    SessionExpired,
)
from iotnexus.identity import sessions, tokens, users
from iotnexus.identity.passwords import Passwords
from iotnexus.identity.sessions import SessionRow
from iotnexus.identity.throttle import Throttle
from iotnexus.identity.users import UserRow

log = structlog.get_logger()


@dataclass(frozen=True)
class RequestMeta:
    request_id: str
    ip: str | None
    user_agent: str | None


@dataclass(frozen=True)
class Principal:
    """The authenticated caller for one request. MFA gating is applied on top of this (api.deps)."""

    session: SessionRow
    user: UserRow

    @property
    def user_id(self) -> uuid.UUID:
        return self.user.id


class IdentityService:
    def __init__(self, engine: AsyncEngine, clock: Clock, passwords: Passwords, throttle: Throttle) -> None:
        self.engine = engine
        self.clock = clock
        self.passwords = passwords
        self.throttle = throttle
        # Set by the MFA service (WP2.3): verifies a TOTP code for the principal, throttled and replay-safe.
        self.totp_step: Callable[[Principal, str, RequestMeta], Awaitable[bool]] | None = None

    def _event(self, action: str, meta: RequestMeta, **kw: object) -> AuditEvent:
        return AuditEvent(action=action, request_id=meta.request_id, ip=meta.ip, **kw)  # type: ignore[arg-type]

    async def login(self, email: str, password: str, meta: RequestMeta) -> tuple[str, Principal]:
        now = self.clock.now()
        email_key = self.throttle.key("email", users.normalise_email(email))
        ip_key = self.throttle.key("ip", meta.ip) if meta.ip else None
        try:
            await self.throttle.attempt([k for k in (email_key, ip_key) if k], now)
        except LoginLocked:
            await record_detached(self.engine, self._event("auth.login_locked", meta, actor_type="anonymous"))
            raise

        async with self.engine.begin() as conn:
            user = await users.by_email(conn, email)
        if user is None:
            self.passwords.verify_dummy(password)
            await record_detached(
                self.engine,
                self._event("auth.login_failed", meta, actor_type="anonymous", details={"reason": "unknown"}),
            )
            raise InvalidCredentials()
        if not self.passwords.verify(user.password_hash, password) or not user.active:
            reason = "deactivated" if not user.active else "bad_password"
            await record_detached(
                self.engine,
                self._event(
                    "auth.login_failed",
                    meta,
                    actor_type="user",
                    actor_id=user.id,
                    target_type="user",
                    target_id=user.id,
                    details={"reason": reason},
                ),
            )
            raise InvalidCredentials()

        await self.throttle.succeeded(meta.ip, now, reset=email_key)
        async with self.engine.begin() as conn:
            if self.passwords.needs_rehash(user.password_hash):
                await users.rehash(conn, user.id, self.passwords.hash(password), now)
            token, session = await sessions.create(conn, user.id, now, meta.ip, meta.user_agent)
            await record(
                conn,
                self._event(
                    "auth.login_succeeded",
                    meta,
                    actor_type="user",
                    actor_id=user.id,
                    target_type="session",
                    target_id=session.id,
                ),
            )
        return token, Principal(session, user)

    async def authenticate(self, token: str | None) -> Principal:
        """Resolve the session cookie. Raises NotAuthenticated or SessionExpired (401).

        Cleanup done on the way to a 401 (deleting an expired session, revoking a deactivated user's sessions)
        must be committed, so the outcome is decided inside the transaction and raised only after it commits.
        Raising inside `engine.begin()` would roll the cleanup back (PR #6 review).
        """
        now = self.clock.now()
        failure: SessionExpired | NotAuthenticated | None = None
        user: UserRow | None = None
        async with self.engine.begin() as conn:
            try:
                session = await sessions.lookup(conn, token, now)
            except sessions.Expired:
                session, failure = None, SessionExpired()
            if session is None:
                failure = failure or NotAuthenticated()
            else:
                user = await users.by_id(conn, session.user_id)
                if user is None or not user.active:
                    await sessions.revoke_all(conn, session.user_id)
                    failure = NotAuthenticated()
                else:
                    session = await sessions.touch(conn, session, now)
        if failure is not None:
            raise failure
        if session is None or user is None:  # unreachable; keeps the type narrowing explicit and fail-closed
            raise NotAuthenticated()
        return Principal(session, user)

    async def logout(self, principal: Principal, meta: RequestMeta) -> None:
        async with self.engine.begin() as conn:
            await sessions.delete(conn, principal.session.id)
            await record(
                conn,
                self._event("auth.logout", meta, actor_type="user", actor_id=principal.user_id),
            )

    async def verify_password_step(self, principal: Principal, password: str, meta: RequestMeta) -> bool:
        """Throttled password check for re-authentication (key `reauth:<user>`, ADR-0015)."""
        now = self.clock.now()
        key = self.throttle.key("reauth", str(principal.user_id))
        await self.throttle.attempt([key], now)
        if self.passwords.verify(principal.user.password_hash, password):
            await self.throttle.reset(key)
            return True
        await record_detached(
            self.engine,
            self._event(
                "auth.reauth_failed",
                meta,
                actor_type="user",
                actor_id=principal.user_id,
                details={"step": "password"},
            ),
        )
        return False

    async def mark_reauthenticated(self, principal: Principal, meta: RequestMeta) -> datetime:
        now = self.clock.now()
        async with self.engine.begin() as conn:
            await sessions.mark_reauthenticated(conn, principal.session.id, now)
            await record(
                conn, self._event("auth.reauthenticated", meta, actor_type="user", actor_id=principal.user_id)
            )
        return now

    async def mfa_enrolled(self, conn: AsyncConnection, user_id: uuid.UUID) -> bool:
        return bool(
            (
                await conn.execute(
                    text("SELECT 1 FROM user_mfa_totp WHERE user_id = :u AND confirmed_at IS NOT NULL"),
                    {"u": user_id},
                )
            ).first()
        )

    async def reauthenticate(
        self, principal: Principal, password: str, totp_code: str | None, meta: RequestMeta
    ) -> bool:
        """D-31: password, plus a current TOTP code when MFA is enabled. Valid for 10 minutes."""
        if not await self.verify_password_step(principal, password, meta):
            return False
        async with self.engine.begin() as conn:
            enrolled = await self.mfa_enrolled(conn, principal.user_id)
        if enrolled:
            if totp_code is None or self.totp_step is None:
                return False  # fail closed until the MFA step is wired (WP2.3)
            if not await self.totp_step(principal, totp_code, meta):
                return False
        await self.mark_reauthenticated(principal, meta)
        return True

    def require_recent_reauth(self, principal: Principal) -> None:
        if not principal.session.recently_reauthenticated(self.clock.now()):
            raise ReauthRequired()

    async def change_password(self, principal: Principal, new_password: str, meta: RequestMeta) -> str:
        """Needs recent re-authentication (D-31). Revokes every other session and rotates this one."""
        self.require_recent_reauth(principal)
        self.passwords.check_policy(new_password, principal.user.email)
        now = self.clock.now()
        async with self.engine.begin() as conn:
            await users.set_password(conn, principal.user_id, self.passwords.hash(new_password), now)
            revoked = await sessions.revoke_all(conn, principal.user_id, except_id=principal.session.id)
            token, _ = await sessions.rotate(conn, principal.session, now, meta.ip, meta.user_agent)
            await record(
                conn,
                self._event(
                    "user.password_changed",
                    meta,
                    actor_type="user",
                    actor_id=principal.user_id,
                    target_type="user",
                    target_id=principal.user_id,
                    details={"other_sessions_revoked": revoked},
                ),
            )
        return token

    async def complete_password_reset(self, token: str, new_password: str, meta: RequestMeta) -> None:
        """D-30: consume a CLI-issued one-time reset link. Single use, throttled, revokes every session."""
        now = self.clock.now()
        token_hash = tokens.parse(token)
        keys = [self.throttle.key("reset", token_hash.hex() if token_hash else "malformed")]
        if meta.ip:
            keys.append(self.throttle.key("ip", meta.ip))
        await self.throttle.attempt(keys, now)
        invalid = NotFound("This reset link is not valid. Ask a platform administrator for a new one.")
        if token_hash is None:
            raise invalid
        async with self.engine.begin() as conn:
            user_id = (
                await conn.execute(
                    text(
                        "SELECT user_id FROM password_reset_tokens WHERE token_hash = :h "
                        "AND used_at IS NULL AND expires_at > :now"
                    ),
                    {"h": token_hash, "now": now},
                )
            ).scalar_one_or_none()
            user = await users.by_id(conn, user_id) if user_id else None
            if user is None or not user.active:
                raise invalid
        self.passwords.check_policy(new_password, user.email)
        async with self.engine.begin() as conn:
            claimed = await conn.execute(
                text(
                    "UPDATE password_reset_tokens SET used_at = :now WHERE token_hash = :h "
                    "AND used_at IS NULL AND expires_at > :now"
                ),
                {"h": token_hash, "now": now},
            )
            if claimed.rowcount != 1:
                raise invalid
            await users.set_password(conn, user.id, self.passwords.hash(new_password), now)
            revoked = await sessions.revoke_all(conn, user.id)
            reset_key = keys[0]
            await record(
                conn,
                self._event(
                    "user.password_reset",
                    meta,
                    actor_type="user",
                    actor_id=user.id,
                    target_type="user",
                    target_id=user.id,
                    details={"sessions_revoked": revoked},
                ),
            )
        await self.throttle.succeeded(meta.ip, now, reset=reset_key)
