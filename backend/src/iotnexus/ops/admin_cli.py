"""Platform-administrator CLI (ADR-0006, AUTHZ_MODEL §3, D-29, D-30).

Runs on the host as iotn_owner, which is the only role that may set `users.is_platform_admin`. There is no
default administrator (TH-24): the first one is created here, and enrols TOTP in the terminal, because the
operator's access to this machine is the trust anchor for the bootstrap (D-29).

Secrets (TOTP seed, recovery codes) are printed once to the operator's terminal and never logged (P2-9,
P2-11). Passwords are read from the TTY (or, for automation, one line on stdin with --password-stdin).
"""

import asyncio
import sys
import uuid
from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from iotnexus.audit.writer import AuditEvent, record
from iotnexus.config import Settings
from iotnexus.identity import recovery_codes, tokens, totp
from iotnexus.identity.crypto import SeedCipher
from iotnexus.identity.passwords import Passwords
from iotnexus.identity.users import normalise_email
from iotnexus.mail import Mailer
from iotnexus.orgs.policy import requires_mfa


def _run[T](coro: Coroutine[Any, Any, T]) -> T:
    """psycopg async cannot use the Windows Proactor loop; operators may run the CLI on a Windows host."""
    if sys.platform == "win32":
        return asyncio.run(coro, loop_factory=asyncio.SelectorEventLoop)
    return asyncio.run(coro)


@dataclass(frozen=True)
class BootstrapResult:
    user_id: uuid.UUID
    totp_secret_b32: str
    otpauth_uri: str
    recovery_codes: list[str]


class AdminCliError(RuntimeError):
    pass


async def _create_platform_admin(
    settings: Settings, passwords: Passwords, email: str, display_name: str, password: str, now: datetime
) -> BootstrapResult:
    passwords.check_policy(password, email)
    cipher = SeedCipher(settings.data_key_bytes())
    secret = totp.new_secret()
    codes = recovery_codes.generate()
    engine = create_async_engine(settings.database_url("owner"))
    try:
        async with engine.begin() as conn:
            exists = (
                await conn.execute(
                    text("SELECT 1 FROM users WHERE email = :e"), {"e": normalise_email(email)}
                )
            ).first()
            if exists:
                raise AdminCliError("a user with this e-mail already exists")
            user_id: uuid.UUID = (
                await conn.execute(
                    text(
                        "INSERT INTO users (email, display_name, password_hash, is_platform_admin) "
                        "VALUES (:e, :n, :h, true) RETURNING id"
                    ),
                    {"e": normalise_email(email), "n": display_name, "h": passwords.hash(password)},
                )
            ).scalar_one()
            await conn.execute(
                text(
                    "INSERT INTO user_mfa_totp (user_id, secret_enc, key_id, confirmed_at) "
                    "VALUES (:u, :s, :k, :now)"
                ),
                {"u": user_id, "s": cipher.encrypt(user_id, secret), "k": cipher.key_id, "now": now},
            )
            for code in codes:
                await conn.execute(
                    text("INSERT INTO user_recovery_codes (user_id, code_hmac) VALUES (:u, :m)"),
                    {"u": user_id, "m": cipher.recovery_code_mac(user_id, code)},
                )
            await record(
                conn,
                AuditEvent(
                    action="platform.admin_created",
                    actor_type="cli",
                    target_type="user",
                    target_id=user_id,
                    details={"mfa": "enrolled"},
                ),
            )
    finally:
        await engine.dispose()
    return BootstrapResult(
        user_id=user_id,
        totp_secret_b32=totp.b32(secret),
        otpauth_uri=totp.otpauth_uri(secret, normalise_email(email)),
        recovery_codes=[recovery_codes.display(c) for c in codes],
    )


def create_platform_admin(
    settings: Settings,
    passwords: Passwords,
    email: str,
    display_name: str,
    password: str,
    *,
    now: datetime | None = None,
) -> BootstrapResult:
    return _run(
        _create_platform_admin(settings, passwords, email, display_name, password, now or datetime.now(UTC))
    )


def print_bootstrap(result: BootstrapResult, env: str, out: Callable[[str], None] = print) -> None:
    out("Platform administrator created.")
    if env == "local":
        out("LOCAL DEMO ONLY: these values are for this development machine.")
    out("Add this TOTP secret to your authenticator app now. It is shown ONCE; it is stored only encrypted.")
    out(f"  secret: {result.totp_secret_b32}")
    out(f"  uri:    {result.otpauth_uri}")
    out("Recovery codes (each works once; keep them offline):")
    for code in result.recovery_codes:
        out(f"  {code}")


# ---------- D-30 / S-4: account resets, platform CLI only ----------

RESET_TTL_MINUTES = 30


async def _with_user(settings: Settings, email: str) -> tuple[Any, uuid.UUID, str]:
    engine = create_async_engine(settings.database_url("owner"))
    async with engine.begin() as conn:
        row = (
            await conn.execute(
                text("SELECT id, status FROM users WHERE email = :e"), {"e": normalise_email(email)}
            )
        ).one_or_none()
    if row is None:
        await engine.dispose()
        raise AdminCliError("no user with this e-mail")
    return engine, row.id, row.status


async def _revoke_and_audit(conn: Any, user_id: uuid.UUID, action: str, **details: object) -> int:
    result = await conn.execute(text("DELETE FROM user_sessions WHERE user_id = :u"), {"u": user_id})
    revoked = int(result.rowcount)
    await record(
        conn,
        AuditEvent(
            action=action,
            actor_type="cli",
            target_type="user",
            target_id=user_id,
            details={"sessions_revoked": revoked, **details},
        ),
    )
    return revoked


async def _reset_password(settings: Settings, email: str, mailer: Mailer, now: datetime) -> None:
    engine, user_id, status = await _with_user(settings, email)
    token, token_hash = tokens.new_token()
    try:
        async with engine.begin() as conn:
            if status != "active":
                raise AdminCliError("the account is deactivated; reactivate it first")
            await conn.execute(
                text(
                    "INSERT INTO password_reset_tokens (user_id, token_hash, created_at, expires_at) "
                    "VALUES (:u, :h, :now, :exp)"
                ),
                {
                    "u": user_id,
                    "h": token_hash,
                    "now": now,
                    "exp": now + timedelta(minutes=RESET_TTL_MINUTES),
                },
            )
            await _revoke_and_audit(conn, user_id, "user.password_reset_issued")
        ok = await mailer.send(
            normalise_email(email),
            "IoT Nexus: reset your password",
            "A platform administrator reset your password. Choose a new one within 30 minutes:\n"
            f"{settings.public_origin}/reset-password#token={token}\n",
            template="password_reset",
        )
        if not ok:  # never fall back to showing the token: invalidate it instead (P2-11)
            async with engine.begin() as conn:
                await conn.execute(
                    text("UPDATE password_reset_tokens SET used_at = :now WHERE token_hash = :h"),
                    {"now": now, "h": token_hash},
                )
            raise AdminCliError(
                "e-mail delivery failed; the reset link was invalidated (check IOTN_SMTP_HOST)"
            )
    finally:
        await engine.dispose()


async def _reset_mfa(settings: Settings, email: str, mailer: Mailer, now: datetime) -> bool:
    """Removes the factor and recovery codes; MFA-required users get a fresh enrolment link (D-29)."""
    engine, user_id, _ = await _with_user(settings, email)
    token, token_hash = tokens.new_token()
    try:
        async with engine.begin() as conn:
            await conn.execute(text("DELETE FROM user_mfa_totp WHERE user_id = :u"), {"u": user_id})
            await conn.execute(text("DELETE FROM user_recovery_codes WHERE user_id = :u"), {"u": user_id})
            platform_admin = (
                await conn.execute(text("SELECT is_platform_admin FROM users WHERE id = :u"), {"u": user_id})
            ).scalar_one()
            roles = (
                (await conn.execute(text("SELECT role FROM iotn_user_memberships(:u)"), {"u": user_id}))
                .scalars()
                .all()
            )
            required = requires_mfa(bool(platform_admin), roles)
            if required:
                await conn.execute(
                    text(
                        "INSERT INTO mfa_enrollment_tokens (user_id, token_hash, created_at, expires_at) "
                        "VALUES (:u, :h, :now, :exp)"
                    ),
                    {"u": user_id, "h": token_hash, "now": now, "exp": now + timedelta(minutes=30)},
                )
            await _revoke_and_audit(conn, user_id, "auth.mfa_reset", enrolment_link=required)
        if required and not await mailer.send(
            normalise_email(email),
            "IoT Nexus: set up multi-factor authentication again",
            "A platform administrator reset your multi-factor authentication. Set it up within 30 minutes:\n"
            f"{settings.public_origin}/mfa/enroll#token={token}\n",
            template="mfa_enrollment",
        ):
            raise AdminCliError("MFA was reset, but the enrolment e-mail failed; run reset-mfa again")
        return required
    finally:
        await engine.dispose()


async def _set_status(settings: Settings, email: str, status: str) -> None:
    engine, user_id, current = await _with_user(settings, email)
    try:
        if current == status:
            raise AdminCliError(f"the account is already {status}")
        async with engine.begin() as conn:
            await conn.execute(
                text("UPDATE users SET status = :s, updated_at = now() WHERE id = :u"),
                {"s": status, "u": user_id},
            )
            await _revoke_and_audit(
                conn, user_id, "user.deactivated" if status == "deactivated" else "user.reactivated"
            )
    finally:
        await engine.dispose()


def reset_password(settings: Settings, email: str, mailer: Mailer, *, now: datetime | None = None) -> None:
    _run(_reset_password(settings, email, mailer, now or datetime.now(UTC)))


def reset_mfa(settings: Settings, email: str, mailer: Mailer, *, now: datetime | None = None) -> bool:
    return _run(_reset_mfa(settings, email, mailer, now or datetime.now(UTC)))


def set_user_status(settings: Settings, email: str, status: str) -> None:
    _run(_set_status(settings, email, status))
