"""WP2.0 integration: transaction-local tenant context (ADR-0005, T-IAM-013 groundwork) and the grants /
SECURITY DEFINER catalogue checks (P2-4, P2-6, P2-7). Runs only against iotn_test_main (I-1)."""

import asyncio
import uuid

import pytest
from sqlalchemy import Engine
from sqlalchemy.ext.asyncio import create_async_engine

from iotnexus.config import Settings
from iotnexus.db.engine import create_engine_for
from iotnexus.db.grants_catalog import find_definer_violations, find_grant_violations
from iotnexus.db.tenancy import current_org, global_transaction, tenant_transaction

pytestmark = pytest.mark.integration


def test_tenant_context_is_transaction_local_and_never_survives_on_the_pool(
    test_settings: Settings, migrated: None
) -> None:
    org_a, org_b = uuid.uuid4(), uuid.uuid4()

    async def run() -> list[uuid.UUID | None]:
        # One pooled connection, same reset rule as production: every transaction reuses it.
        engine = create_async_engine(
            test_settings.database_url("app"), pool_size=1, max_overflow=0, pool_reset_on_return="rollback"
        )
        seen: list[uuid.UUID | None] = []
        try:
            async with tenant_transaction(engine, org_a) as conn:
                seen.append(await current_org(conn))
            async with global_transaction(engine) as conn:
                seen.append(await current_org(conn))
            try:
                async with tenant_transaction(engine, org_b) as conn:
                    seen.append(await current_org(conn))
                    raise RuntimeError("boom")
            except RuntimeError:
                pass
            async with global_transaction(engine) as conn:
                seen.append(await current_org(conn))
        finally:
            await engine.dispose()
        return seen

    assert asyncio.run(run()) == [org_a, None, org_b, None]


def test_tenant_transaction_rejects_non_uuid(test_settings: Settings) -> None:
    async def run() -> None:
        engine = create_engine_for(test_settings, "app")
        try:
            async with tenant_transaction(engine, "not-a-uuid"):  # type: ignore[arg-type]
                pass
        finally:
            await engine.dispose()

    with pytest.raises(TypeError):
        asyncio.run(run())


def test_grant_and_definer_catalogue_is_clean(owner_engine: Engine, migrated: None) -> None:
    with owner_engine.connect() as c:
        assert find_grant_violations(c) == []
        assert find_definer_violations(c) == []
