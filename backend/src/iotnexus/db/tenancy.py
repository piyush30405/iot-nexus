"""Transaction scopes for tenant-scoped and global work (ADR-0005 layer 3, P2-5).

`tenant_transaction` sets `app.org_id` with `set_config(..., true)`: the value is transaction-local, so it
is discarded at COMMIT/ROLLBACK and can never survive on a pooled connection (T-IAM-013). If code inside
the block commits early, the next statement runs without context and RLS returns no rows (fails closed).
Session-level setting of the tenant GUC is forbidden anywhere in the code base (unit lint test).
"""

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

_SET_ORG = text("SELECT set_config('app.org_id', :org_id, true)")
_GET_ORG = text("SELECT iotn_current_org()")


@asynccontextmanager
async def tenant_transaction(engine: AsyncEngine, org_id: uuid.UUID) -> AsyncIterator[AsyncConnection]:
    """One transaction with RLS scoped to `org_id`. `org_id` must come from a resolved TenantContext."""
    if not isinstance(org_id, uuid.UUID):  # defensive: never accept raw strings from transport code
        raise TypeError("org_id must be a uuid.UUID")
    async with engine.begin() as conn:
        await conn.execute(_SET_ORG, {"org_id": str(org_id)})
        yield conn


@asynccontextmanager
async def global_transaction(engine: AsyncEngine) -> AsyncIterator[AsyncConnection]:
    """One transaction with no tenant context: RLS-protected tables return no rows (deny by default)."""
    async with engine.begin() as conn:
        yield conn


async def current_org(conn: AsyncConnection) -> uuid.UUID | None:
    value = (await conn.execute(_GET_ORG)).scalar_one()
    return value if value is None or isinstance(value, uuid.UUID) else uuid.UUID(str(value))
