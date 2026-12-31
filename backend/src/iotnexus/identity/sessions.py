"""Server-side sessions (ADR-0006, FR-IAM-007, TH-02).

Cookie holds a 32-byte random token; the database stores only its SHA-256. Idle timeout 30 min (sliding),
absolute lifetime 12 h. `last_seen_at` is written at most once per minute. A new token is issued at login
and again when MFA completes (rotation: no fixation, no privilege change on an old token).
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from iotnexus.identity import tokens

IDLE = timedelta(minutes=30)
ABSOLUTE = timedelta(hours=12)
TOUCH_EVERY = timedelta(minutes=1)
REAUTH_WINDOW = timedelta(minutes=10)  # D-31


@dataclass(frozen=True)
class SessionRow:
    id: uuid.UUID
    user_id: uuid.UUID
    created_at: datetime
    last_seen_at: datetime
    idle_expires_at: datetime
    absolute_expires_at: datetime
    mfa_verified_at: datetime | None
    reauth_at: datetime | None

    def recently_reauthenticated(self, now: datetime) -> bool:
        return self.reauth_at is not None and now - self.reauth_at <= REAUTH_WINDOW


_COLUMNS = (
    "id, user_id, created_at, last_seen_at, idle_expires_at, absolute_expires_at, mfa_verified_at, reauth_at"
)


async def create(
    conn: AsyncConnection,
    user_id: uuid.UUID,
    now: datetime,
    ip: str | None,
    user_agent: str | None,
    *,
    absolute_expires_at: datetime | None = None,
    mfa_verified_at: datetime | None = None,
    reauth_at: datetime | None = None,
) -> tuple[str, SessionRow]:
    token, token_hash = tokens.new_token()
    absolute = absolute_expires_at or now + ABSOLUTE
    row = (
        await conn.execute(
            text(
                f"""
                INSERT INTO user_sessions (user_id, token_hash, created_at, last_seen_at, idle_expires_at,
                    absolute_expires_at, mfa_verified_at, reauth_at, ip, user_agent)
                VALUES (:u, :h, :now, :now, :idle, :abs, :mfa, :reauth, CAST(:ip AS inet), :ua)
                RETURNING {_COLUMNS}
                """  # noqa: S608 - fixed column list, no input
            ),
            {
                "u": user_id,
                "h": token_hash,
                "now": now,
                "idle": min(now + IDLE, absolute),
                "abs": absolute,
                "mfa": mfa_verified_at,
                "reauth": reauth_at,
                "ip": ip,
                "ua": (user_agent or "")[:256] or None,
            },
        )
    ).one()
    return token, SessionRow(*row)


class Expired(Exception):
    """The token matched a session that has passed its idle or absolute expiry (row now deleted)."""


async def lookup(conn: AsyncConnection, token: str | None, now: datetime) -> SessionRow | None:
    """The live session for a cookie token, or None if unknown. Raises Expired (and deletes the row)."""
    token_hash = tokens.parse(token)
    if token_hash is None:
        return None
    row = (
        await conn.execute(
            text(f"SELECT {_COLUMNS} FROM user_sessions WHERE token_hash = :h"),  # noqa: S608
            {"h": token_hash},
        )
    ).one_or_none()
    if row is None:
        return None
    session = SessionRow(*row)
    if now >= session.idle_expires_at or now >= session.absolute_expires_at:
        await conn.execute(text("DELETE FROM user_sessions WHERE id = :i"), {"i": session.id})
        raise Expired()
    return session


async def touch(conn: AsyncConnection, session: SessionRow, now: datetime) -> SessionRow:
    if now - session.last_seen_at < TOUCH_EVERY:
        return session
    idle = min(now + IDLE, session.absolute_expires_at)
    await conn.execute(
        text("UPDATE user_sessions SET last_seen_at = :now, idle_expires_at = :idle WHERE id = :i"),
        {"now": now, "idle": idle, "i": session.id},
    )
    return SessionRow(
        session.id,
        session.user_id,
        session.created_at,
        now,
        idle,
        session.absolute_expires_at,
        session.mfa_verified_at,
        session.reauth_at,
    )


async def rotate(
    conn: AsyncConnection,
    session: SessionRow,
    now: datetime,
    ip: str | None,
    user_agent: str | None,
    *,
    mfa_verified_at: datetime | None = None,
    reauth_at: datetime | None = None,
) -> tuple[str, SessionRow]:
    """Replace the token; keep the original absolute expiry (rotation never extends a session's life)."""
    await conn.execute(text("DELETE FROM user_sessions WHERE id = :i"), {"i": session.id})
    return await create(
        conn,
        session.user_id,
        now,
        ip,
        user_agent,
        absolute_expires_at=session.absolute_expires_at,
        mfa_verified_at=mfa_verified_at if mfa_verified_at is not None else session.mfa_verified_at,
        reauth_at=reauth_at if reauth_at is not None else session.reauth_at,
    )


async def mark_reauthenticated(conn: AsyncConnection, session_id: uuid.UUID, now: datetime) -> None:
    await conn.execute(
        text("UPDATE user_sessions SET reauth_at = :now WHERE id = :i"), {"now": now, "i": session_id}
    )


async def delete(conn: AsyncConnection, session_id: uuid.UUID) -> None:
    await conn.execute(text("DELETE FROM user_sessions WHERE id = :i"), {"i": session_id})


async def revoke_all(conn: AsyncConnection, user_id: uuid.UUID, *, except_id: uuid.UUID | None = None) -> int:
    result = await conn.execute(
        text("DELETE FROM user_sessions WHERE user_id = :u AND id IS DISTINCT FROM :keep"),
        {"u": user_id, "keep": except_id},
    )
    return int(result.rowcount)


async def delete_expired(conn: AsyncConnection, now: datetime) -> int:
    result = await conn.execute(
        text("DELETE FROM user_sessions WHERE idle_expires_at <= :now OR absolute_expires_at <= :now"),
        {"now": now},
    )
    return int(result.rowcount)
