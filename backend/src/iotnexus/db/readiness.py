"""Dependency readiness (FR-OPS-002): DB reachable and schema at the expected migration head."""

import asyncio

import structlog
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, ProgrammingError
from sqlalchemy.ext.asyncio import AsyncEngine

log = structlog.get_logger()


async def check_database(engine: AsyncEngine, expected_head: str, timeout_s: float = 3.0) -> dict[str, str]:
    try:
        async with asyncio.timeout(timeout_s), engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
            try:
                version = (
                    await conn.execute(text("SELECT version_num FROM alembic_version"))
                ).scalar_one_or_none()
            except ProgrammingError:
                return {"database": "ok", "migrations": "not_initialised"}
    except (TimeoutError, OSError, DBAPIError) as exc:
        # Log the error class only: driver messages can contain host names and user names.
        log.warning("readiness.database_unreachable", error_class=type(exc).__name__)
        return {"database": "unreachable"}
    return {"database": "ok", "migrations": "at_head" if version == expected_head else "behind"}


def is_ready(checks: dict[str, str]) -> bool:
    return all(v in ("ok", "at_head") for v in checks.values())
