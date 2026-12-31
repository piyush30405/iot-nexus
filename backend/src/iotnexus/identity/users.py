"""User repository (global table; identity module only, DATA_MODEL §3.1)."""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection


@dataclass(frozen=True)
class UserRow:
    id: uuid.UUID
    email: str
    display_name: str
    password_hash: str
    is_platform_admin: bool
    status: str
    password_changed_at: datetime

    @property
    def active(self) -> bool:
        return self.status == "active"


_COLUMNS = "id, email, display_name, password_hash, is_platform_admin, status, password_changed_at"


def normalise_email(email: str) -> str:
    return email.strip().casefold()


async def by_email(conn: AsyncConnection, email: str) -> UserRow | None:
    row = (
        await conn.execute(
            text(f"SELECT {_COLUMNS} FROM users WHERE email = :e"),  # noqa: S608 - fixed column list
            {"e": normalise_email(email)},
        )
    ).one_or_none()
    return UserRow(*row) if row else None


async def by_id(conn: AsyncConnection, user_id: uuid.UUID) -> UserRow | None:
    row = (
        await conn.execute(text(f"SELECT {_COLUMNS} FROM users WHERE id = :i"), {"i": user_id})  # noqa: S608
    ).one_or_none()
    return UserRow(*row) if row else None


async def insert(conn: AsyncConnection, email: str, display_name: str, password_hash: str) -> uuid.UUID:
    user_id: uuid.UUID = (
        await conn.execute(
            text("INSERT INTO users (email, display_name, password_hash) VALUES (:e, :n, :h) RETURNING id"),
            {"e": normalise_email(email), "n": display_name, "h": password_hash},
        )
    ).scalar_one()
    return user_id


async def set_password(conn: AsyncConnection, user_id: uuid.UUID, password_hash: str, now: datetime) -> None:
    await conn.execute(
        text(
            "UPDATE users SET password_hash = :h, password_changed_at = :now, updated_at = :now WHERE id = :i"
        ),
        {"h": password_hash, "now": now, "i": user_id},
    )


async def rehash(conn: AsyncConnection, user_id: uuid.UUID, password_hash: str, now: datetime) -> None:
    """Upgrade the stored hash to current parameters; not a password change (no session revocation)."""
    await conn.execute(
        text("UPDATE users SET password_hash = :h, updated_at = :now WHERE id = :i"),
        {"h": password_hash, "now": now, "i": user_id},
    )
