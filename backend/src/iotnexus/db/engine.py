from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from iotnexus.config import DbRole, Settings


def create_engine_for(settings: Settings, role: DbRole = "app") -> AsyncEngine:
    # Pool returns connections rolled back, so transaction-local tenant context can never leak (ADR-0005).
    return create_async_engine(
        settings.database_url(role),
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=5,
        pool_reset_on_return="rollback",
    )
