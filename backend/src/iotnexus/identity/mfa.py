"""Admin MFA (ADR-0006 C-6.1, I-4, D-29, D-31; conditions P2-1, P2-2, P2-3, P2-9, P2-10).

- Enrolment proof (D-29): an MFA-required user who has never enrolled needs a single-use, short-lived
  enrolment token bound to their account (e-mailed, or issued at invitation acceptance). Password alone is
  never enough. Voluntary enrolment by other users needs a recent re-authentication. Replacing an existing
  authenticator needs a recent re-authentication with password *and* current TOTP (D-31).
- Verification: TOTP (±1 step) with replay protection: a code is accepted only for a step greater than the
  last one used, enforced by a single conditional UPDATE (race-safe). Recovery codes are HMAC'd, single use,
  consumed by a conditional UPDATE (P2-10). All attempts go through the shared throttle (`mfa:<user>`).
- Completing verification or enrolment rotates the session token and sets `mfa_verified_at`.
"""

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from iotnexus.audit.writer import AuditEvent, record, record_detached
from iotnexus.errors import (
    Conflict,
    MfaEnrollmentRequired,
    MfaRequired,
    NotFound,
    PermissionDenied,
    ReauthRequired,
    ValidationFailed,
)
from iotnexus.identity import recovery_codes, sessions, tokens, totp
from iotnexus.identity.crypto import SeedCipher
from iotnexus.identity.service import IdentityService, Principal, RequestMeta

ENROLLMENT_TOKEN_TTL = timedelta(minutes=30)  # D-29

# Decides whether a user must use MFA (platform admin or org-admin permissions anywhere, AUTHZ §2.3).
# Supplied by the api layer, which composes identity with orgs (keeps identity below orgs, ADR-0001).
RequirementCheck = Callable[[AsyncConnection, Principal], Awaitable[bool]]


@dataclass(frozen=True)
class MfaState:
    required: bool
    enrolled: bool
    verified: bool
    recovery_codes_remaining: int
    pending: bool


@dataclass(frozen=True)
class EnrollmentStart:
    secret_b32: str
    otpauth_uri: str
    qr_svg: str


@dataclass(frozen=True)
class _Totp:
    secret_enc: bytes | None
    key_id: int
    confirmed_at: datetime | None
    last_used_step: int | None
    pending_secret_enc: bytes | None

    @property
    def enrolled(self) -> bool:
        return self.secret_enc is not None and self.confirmed_at is not None


class MfaService:
    def __init__(
        self,
        identity: IdentityService,
        cipher: SeedCipher,
        requirement: RequirementCheck,
        *,
        enforce_for_admins: bool = True,
    ) -> None:
        self.identity = identity
        self._requirement = requirement
        self.engine = identity.engine
        self.clock = identity.clock
        self.cipher = cipher
        self.enforce_for_admins = enforce_for_admins
        identity.totp_step = self.verify_totp_for_reauth

    # ---------- state ----------

    async def _totp(self, conn: AsyncConnection, user_id: uuid.UUID) -> _Totp | None:
        row = (
            await conn.execute(
                text(
                    "SELECT secret_enc, key_id, confirmed_at, last_used_step, pending_secret_enc "
                    "FROM user_mfa_totp WHERE user_id = :u"
                ),
                {"u": user_id},
            )
        ).one_or_none()
        return _Totp(*row) if row else None

    async def is_required(self, conn: AsyncConnection, principal: Principal) -> bool:
        if not self.enforce_for_admins:
            return False
        return await self._requirement(conn, principal)

    async def state(self, principal: Principal) -> MfaState:
        async with self.engine.begin() as conn:
            required = await self.is_required(conn, principal)
            row = await self._totp(conn, principal.user_id)
            remaining = (
                await conn.execute(
                    text("SELECT count(*) FROM user_recovery_codes WHERE user_id = :u AND used_at IS NULL"),
                    {"u": principal.user_id},
                )
            ).scalar_one()
        return MfaState(
            required=required,
            enrolled=bool(row and row.enrolled),
            verified=principal.session.mfa_verified_at is not None,
            recovery_codes_remaining=int(remaining),
            pending=bool(row and row.pending_secret_enc is not None),
        )

    async def gate(self, principal: Principal) -> None:
        """P2-1 / I-4: until MFA is complete, a session grants no permission at all.

        Required users who never enrolled get `mfa_enrollment_required`; anyone enrolled (required or
        voluntary) must have verified in this session.
        """
        state = await self.state(principal)
        if state.required and not state.enrolled:
            raise MfaEnrollmentRequired()
        if state.enrolled and not state.verified:
            raise MfaRequired()

    def _event(self, action: str, principal: Principal, meta: RequestMeta, **details: object) -> AuditEvent:
        return AuditEvent(
            action=action,
            actor_type="user",
            actor_id=principal.user_id,
            target_type="user",
            target_id=principal.user_id,
            request_id=meta.request_id,
            ip=meta.ip,
            details=dict(details),
        )

    # ---------- enrolment tokens (D-29, P2-2) ----------

    async def issue_enrollment_token(self, conn: AsyncConnection, user_id: uuid.UUID) -> str:
        """Single-use, 30-minute token bound to one user. The caller delivers it by e-mail (A-1)."""
        token, token_hash = tokens.new_token()
        now = self.clock.now()
        await conn.execute(
            text(
                "INSERT INTO mfa_enrollment_tokens (user_id, token_hash, created_at, expires_at) "
                "VALUES (:u, :h, :now, :exp)"
            ),
            {"u": user_id, "h": token_hash, "now": now, "exp": now + ENROLLMENT_TOKEN_TTL},
        )
        return token

    async def _enrollment_token_valid(
        self, conn: AsyncConnection, user_id: uuid.UUID, token: str | None
    ) -> bool:
        token_hash = tokens.parse(token)
        if token_hash is None:
            return False
        row = (
            await conn.execute(
                text(
                    "SELECT 1 FROM mfa_enrollment_tokens WHERE token_hash = :h AND user_id = :u "
                    "AND used_at IS NULL AND expires_at > :now"
                ),
                {"h": token_hash, "u": user_id, "now": self.clock.now()},
            )
        ).first()
        return row is not None

    async def _consume_enrollment_token(
        self, conn: AsyncConnection, user_id: uuid.UUID, token: str | None
    ) -> bool:
        token_hash = tokens.parse(token)
        if token_hash is None:
            return False
        result = await conn.execute(
            text(
                "UPDATE mfa_enrollment_tokens SET used_at = :now WHERE token_hash = :h AND user_id = :u "
                "AND used_at IS NULL AND expires_at > :now"
            ),
            {"h": token_hash, "u": user_id, "now": self.clock.now()},
        )
        return result.rowcount == 1

    # ---------- enrolment ----------

    async def _check_enrollment_proof(
        self, conn: AsyncConnection, principal: Principal, enrollment_token: str | None
    ) -> tuple[bool, bool]:
        """Returns (replacing, uses_token). Raises if the caller may not (re)enrol now."""
        current = await self._totp(conn, principal.user_id)
        now = self.clock.now()
        if current and current.enrolled:  # replacing: verified session + password-and-TOTP re-auth (D-31)
            if principal.session.mfa_verified_at is None:
                raise MfaRequired()
            if not principal.session.recently_reauthenticated(now):
                raise ReauthRequired()
            return True, False
        if await self.is_required(conn, principal):  # first enrolment of an MFA-required user (D-29)
            if not await self._enrollment_token_valid(conn, principal.user_id, enrollment_token):
                raise PermissionDenied(
                    "A valid enrolment link is required to set up multi-factor authentication."
                )
            return False, True
        if not principal.session.recently_reauthenticated(now):  # voluntary enrolment
            raise ReauthRequired()
        return False, False

    async def start_enrollment(
        self, principal: Principal, enrollment_token: str | None, meta: RequestMeta
    ) -> EnrollmentStart:
        secret = totp.new_secret()
        async with self.engine.begin() as conn:
            await self._check_enrollment_proof(conn, principal, enrollment_token)
            blob = self.cipher.encrypt(principal.user_id, secret)
            now = self.clock.now()
            await conn.execute(
                text(
                    """
                    INSERT INTO user_mfa_totp (user_id, pending_secret_enc, pending_created_at, key_id)
                    VALUES (:u, :b, :now, :k)
                    ON CONFLICT (user_id) DO UPDATE
                        SET pending_secret_enc = :b, pending_created_at = :now, key_id = :k
                    """
                ),
                {"u": principal.user_id, "b": blob, "now": now, "k": self.cipher.key_id},
            )
            await record(conn, self._event("auth.mfa_enrollment_started", principal, meta))
        uri = totp.otpauth_uri(secret, principal.user.email)
        return EnrollmentStart(secret_b32=totp.b32(secret), otpauth_uri=uri, qr_svg=totp.qr_svg(uri))

    async def confirm_enrollment(
        self, principal: Principal, code: str, enrollment_token: str | None, meta: RequestMeta
    ) -> tuple[str, list[str]]:
        """Prove possession of the pending seed; returns (new session token, recovery codes shown once)."""
        await self._throttled(principal, meta)
        now = self.clock.now()
        async with self.engine.begin() as conn:
            replacing, uses_token = await self._check_enrollment_proof(conn, principal, enrollment_token)
            row = await self._totp(conn, principal.user_id)
            if row is None or row.pending_secret_enc is None:
                raise NotFound("No multi-factor enrolment is in progress.")
            pending = self.cipher.decrypt(principal.user_id, row.pending_secret_enc, row.key_id)
            step = totp.match_step(pending, code, now)
            if step is None:
                failed = True
            else:
                failed = False
                if uses_token and not await self._consume_enrollment_token(
                    conn, principal.user_id, enrollment_token
                ):
                    raise PermissionDenied(
                        "A valid enrolment link is required to set up multi-factor authentication."
                    )
                await conn.execute(
                    text(
                        "UPDATE user_mfa_totp SET secret_enc = pending_secret_enc, "
                        "pending_secret_enc = NULL, pending_created_at = NULL, confirmed_at = :now, "
                        "last_used_step = :s WHERE user_id = :u"
                    ),
                    {"now": now, "s": step, "u": principal.user_id},
                )
                codes = await self._replace_recovery_codes(conn, principal.user_id)
                revoked = await sessions.revoke_all(conn, principal.user_id, except_id=principal.session.id)
                token, _ = await sessions.rotate(
                    conn, principal.session, now, meta.ip, meta.user_agent, mfa_verified_at=now
                )
                await record(
                    conn,
                    self._event(
                        "auth.mfa_replaced" if replacing else "auth.mfa_enrolled",
                        principal,
                        meta,
                        other_sessions_revoked=revoked,
                    ),
                )
        if failed:
            await self._failed(principal, meta, "enrollment")
            raise ValidationFailed("The verification code is not valid.", details=[("code", "invalid")])
        await self._succeeded(principal, meta)
        return token, [recovery_codes.display(c) for c in codes]

    async def _replace_recovery_codes(self, conn: AsyncConnection, user_id: uuid.UUID) -> list[str]:
        codes = recovery_codes.generate()
        await conn.execute(text("DELETE FROM user_recovery_codes WHERE user_id = :u"), {"u": user_id})
        for code in codes:
            await conn.execute(
                text("INSERT INTO user_recovery_codes (user_id, code_hmac) VALUES (:u, :m)"),
                {"u": user_id, "m": self.cipher.recovery_code_mac(user_id, code)},
            )
        return codes

    # ---------- verification ----------

    async def _throttled(self, principal: Principal, meta: RequestMeta) -> None:
        keys = [self.identity.throttle.key("mfa", str(principal.user_id))]
        if meta.ip:
            keys.append(self.identity.throttle.key("ip", meta.ip))
        await self.identity.throttle.attempt(keys, self.clock.now())

    async def _succeeded(self, principal: Principal, meta: RequestMeta) -> None:
        throttle = self.identity.throttle
        await throttle.succeeded(meta.ip, self.clock.now(), reset=throttle.key("mfa", str(principal.user_id)))

    async def _failed(self, principal: Principal, meta: RequestMeta, kind: str) -> None:
        await record_detached(self.engine, self._event("auth.mfa_failed", principal, meta, kind=kind))

    async def _use_totp(self, conn: AsyncConnection, principal: Principal, code: str) -> bool:
        row = await self._totp(conn, principal.user_id)
        if row is None or not row.enrolled or row.secret_enc is None:
            return False
        secret = self.cipher.decrypt(principal.user_id, row.secret_enc, row.key_id)
        step = totp.match_step(secret, code, self.clock.now())
        if step is None:
            return False
        # P2-3 replay protection: a step is usable once; concurrent use of one code succeeds at most once.
        result = await conn.execute(
            text(
                "UPDATE user_mfa_totp SET last_used_step = :s WHERE user_id = :u "
                "AND (last_used_step IS NULL OR last_used_step < :s)"
            ),
            {"s": step, "u": principal.user_id},
        )
        return result.rowcount == 1

    async def _use_recovery_code(self, conn: AsyncConnection, principal: Principal, entered: str) -> bool:
        code = recovery_codes.normalise(entered)
        if code is None:
            return False
        result = await conn.execute(
            text(
                "UPDATE user_recovery_codes SET used_at = :now WHERE user_id = :u AND code_hmac = :m "
                "AND used_at IS NULL"
            ),
            {
                "now": self.clock.now(),
                "u": principal.user_id,
                "m": self.cipher.recovery_code_mac(principal.user_id, code),
            },
        )
        return result.rowcount == 1

    async def verify(
        self, principal: Principal, code: str | None, recovery_code: str | None, meta: RequestMeta
    ) -> str:
        """Complete the MFA step for this session. Returns the rotated session token."""
        if (code is None) == (recovery_code is None):
            raise ValidationFailed("Provide either a verification code or a recovery code.")
        await self._throttled(principal, meta)
        now = self.clock.now()
        async with self.engine.begin() as conn:
            ok = (
                await self._use_totp(conn, principal, code)
                if code is not None
                else await self._use_recovery_code(conn, principal, recovery_code or "")
            )
            if ok:
                token, _ = await sessions.rotate(
                    conn, principal.session, now, meta.ip, meta.user_agent, mfa_verified_at=now
                )
                action = "auth.mfa_verified" if code is not None else "auth.mfa_recovery_code_used"
                await record(conn, self._event(action, principal, meta))
        if not ok:
            await self._failed(principal, meta, "totp" if code is not None else "recovery_code")
            raise ValidationFailed("The verification code is not valid.", details=[("code", "invalid")])
        await self._succeeded(principal, meta)
        return token

    async def verify_totp_for_reauth(self, principal: Principal, code: str, meta: RequestMeta) -> bool:
        """TOTP step of re-authentication (D-31): same throttle and replay rules."""
        await self._throttled(principal, meta)
        async with self.engine.begin() as conn:
            ok = await self._use_totp(conn, principal, code)
        if ok:
            await self._succeeded(principal, meta)
        else:
            await self._failed(principal, meta, "reauth")
        return ok

    # ---------- management ----------

    async def regenerate_recovery_codes(self, principal: Principal, meta: RequestMeta) -> list[str]:
        self.identity.require_recent_reauth(principal)
        async with self.engine.begin() as conn:
            row = await self._totp(conn, principal.user_id)
            if row is None or not row.enrolled:
                raise Conflict("Multi-factor authentication is not enabled.")
            codes = await self._replace_recovery_codes(conn, principal.user_id)
            await record(conn, self._event("auth.mfa_recovery_codes_regenerated", principal, meta))
        return [recovery_codes.display(c) for c in codes]

    async def disable(self, principal: Principal, meta: RequestMeta) -> None:
        """Only for users who are not MFA-required; they may replace but never disable (PHASE_2_PLAN §3.6)."""
        self.identity.require_recent_reauth(principal)
        async with self.engine.begin() as conn:
            if await self.is_required(conn, principal):
                raise Conflict("Multi-factor authentication is mandatory for your account.")
            await conn.execute(text("DELETE FROM user_mfa_totp WHERE user_id = :u"), {"u": principal.user_id})
            await conn.execute(
                text("DELETE FROM user_recovery_codes WHERE user_id = :u"), {"u": principal.user_id}
            )
            revoked = await sessions.revoke_all(conn, principal.user_id, except_id=principal.session.id)
            await record(
                conn, self._event("auth.mfa_disabled", principal, meta, other_sessions_revoked=revoked)
            )
