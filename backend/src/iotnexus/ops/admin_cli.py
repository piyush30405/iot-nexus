"""Platform-administrator CLI (ADR-0006, AUTHZ_MODEL §3, D-29, D-30).

Runs on the host as iotn_owner, which is the only role that may set `users.is_platform_admin`. There is no
default administrator (TH-24): the first one is created here, and enrols TOTP in the terminal, because the
operator's access to this machine is the trust anchor for the bootstrap (D-29).

Secrets (TOTP seed, recovery codes) are printed once to the operator's terminal and never logged (P2-9,
P2-11). Passwords are read from the TTY (or, for automation, one line on stdin with --password-stdin).
"""

import asyncio
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from iotnexus.audit.writer import AuditEvent, record
from iotnexus.config import Settings
from iotnexus.identity import recovery_codes, totp
from iotnexus.identity.crypto import SeedCipher
from iotnexus.identity.passwords import Passwords
from iotnexus.identity.users import normalise_email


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
    return asyncio.run(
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
