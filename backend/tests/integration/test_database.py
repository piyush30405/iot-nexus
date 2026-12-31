"""Integration: T-OPS-005 migrations, T-OPS-007 versions/extensions, readiness, T-IAM-003/012 RLS harness,
T-OPS-009 retention guard. Runs only against iotn_test_main (I-1)."""

import asyncio
import uuid
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import ProgrammingError

from iotnexus.config import Settings
from iotnexus.db import migrate
from iotnexus.db.engine import create_engine_for
from iotnexus.db.readiness import check_database
from iotnexus.db.rls_catalog import find_rls_violations, tables_visible_without_context, tenant_tables
from iotnexus.ops.retention import RetentionReductionNotApproved, current_retention, set_retention

pytestmark = pytest.mark.integration
REPO = Path(__file__).resolve().parents[3]


def readiness(settings: Settings) -> dict[str, str]:
    async def run() -> dict[str, str]:
        engine = create_engine_for(settings, "app")
        try:
            return await check_database(engine, migrate.head_revision())
        finally:
            await engine.dispose()

    return asyncio.run(run())


def test_migrations_downgrade_to_base_and_upgrade_to_head(
    test_settings: Settings, owner_engine: Engine
) -> None:
    migrate.upgrade(test_settings)
    migrate.downgrade(test_settings, "base")
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT to_regprocedure('iotn_current_org()')")).scalar() is None
    migrate.upgrade(test_settings)
    assert readiness(test_settings) == {"database": "ok", "migrations": "at_head"}
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT version_num FROM alembic_version")).scalar() == migrate.head_revision()


def test_readiness_reports_behind_when_schema_is_not_at_head(test_settings: Settings) -> None:
    migrate.downgrade(test_settings, "base")
    try:
        # After a downgrade to base the app role can no longer read alembic_version (grant was revoked).
        assert readiness(test_settings)["migrations"] in ("behind", "not_initialised")
    finally:
        migrate.upgrade(test_settings)


def test_versions_and_extensions_match_lock(owner_engine: Engine, migrated: None) -> None:
    lines = (REPO / "infra" / "versions.lock").read_text(encoding="utf-8").splitlines()
    lock = dict(line.split("=", 1) for line in lines if line and not line.startswith("#"))
    with owner_engine.connect() as c:
        assert c.execute(text("SHOW server_version")).scalar() == lock["postgres_server_version"]
        exts = {
            r.extname: r.extversion for r in c.execute(text("SELECT extname, extversion FROM pg_extension"))
        }
        assert exts["timescaledb"] == lock["timescaledb_version"]
        assert exts["citext"] == lock["citext_version"]
        assert set(exts) <= set(lock["allowed_extensions"].split(","))
        assert c.execute(text("SHOW timescaledb.telemetry_level")).scalar() == "off"


def test_role_attributes(owner_engine: Engine) -> None:
    query = text(
        "SELECT rolname, rolsuper, rolbypassrls, rolcanlogin, rolcreaterole FROM pg_roles "
        "WHERE rolname LIKE 'iotn_%'"
    )
    with owner_engine.connect() as c:
        roles = {r.rolname: r for r in c.execute(query)}
    assert set(roles) == {"iotn_owner", "iotn_app", "iotn_platform", "iotn_definer"}
    assert not any(r.rolsuper or r.rolcreaterole for r in roles.values())
    # D-27: the definer-function owner bypasses RLS but can never log in.
    assert roles["iotn_definer"].rolbypassrls and not roles["iotn_definer"].rolcanlogin
    assert not roles["iotn_app"].rolbypassrls
    assert not roles["iotn_owner"].rolbypassrls
    assert roles["iotn_platform"].rolbypassrls


def test_rls_harness_detects_unprotected_table_and_accepts_protected_one(
    owner_engine: Engine, app_engine: Engine, migrated: None
) -> None:
    # A probe table proves the harness catches a missing policy and that FORCE RLS denies by default.
    org_a, org_b = uuid.uuid4(), uuid.uuid4()
    with owner_engine.begin() as c:
        assert find_rls_violations(c) == []
        c.execute(text("CREATE TABLE rls_probe (id int PRIMARY KEY, organization_id uuid NOT NULL)"))
        c.execute(text("INSERT INTO rls_probe VALUES (1, :a), (2, :b)"), {"a": org_a, "b": org_b})
    try:
        with owner_engine.connect() as c:
            assert find_rls_violations(c) == [
                "rls_probe: missing rls_enabled, rls_forced, org_isolation_policy"
            ]
        with app_engine.connect() as c:
            assert tables_visible_without_context(c, ["rls_probe"]) == ["rls_probe"]  # leak detected

        with owner_engine.begin() as c:
            c.execute(text("ALTER TABLE rls_probe ENABLE ROW LEVEL SECURITY"))
            c.execute(text("ALTER TABLE rls_probe FORCE ROW LEVEL SECURITY"))
            c.execute(
                text(
                    "CREATE POLICY org_isolation ON rls_probe USING (organization_id = iotn_current_org()) "
                    "WITH CHECK (organization_id = iotn_current_org())"
                )
            )
        with owner_engine.connect() as c:
            assert find_rls_violations(c) == []
            assert "rls_probe" in tenant_tables(c)
        with app_engine.connect() as c:
            assert tables_visible_without_context(c, ["rls_probe"]) == []
        with app_engine.begin() as c:
            c.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_a)})
            assert c.execute(text("SELECT id FROM rls_probe")).scalars().all() == [1]
            with pytest.raises(ProgrammingError, match="row-level security"):
                c.execute(text("INSERT INTO rls_probe VALUES (3, :b)"), {"b": org_b})
        with app_engine.connect() as c:  # transaction-local context is gone in the next transaction
            assert c.execute(text("SELECT count(*) FROM rls_probe")).scalar() == 0
    finally:
        with owner_engine.begin() as c:
            c.execute(text("DROP TABLE IF EXISTS rls_probe"))


def test_retention_guard_blocks_unapproved_reduction(owner_engine: Engine, migrated: None) -> None:
    audit: list[dict[str, Any]] = []
    with owner_engine.begin() as c:
        c.execute(text("CREATE TABLE ret_probe (time timestamptz NOT NULL, v double precision)"))
        c.execute(text("SELECT create_hypertable('ret_probe', by_range('time'))"))
    try:
        with owner_engine.begin() as c:
            assert set_retention(c, "ret_probe", "30 days", None, audit.append) is False
        with owner_engine.begin() as c, pytest.raises(RetentionReductionNotApproved):
            set_retention(c, "ret_probe", "7 days", None, audit.append)
        with owner_engine.connect() as c:
            assert current_retention(c, "ret_probe") == "30 days"  # unchanged
        with owner_engine.begin() as c:
            assert set_retention(c, "ret_probe", "7 days", "D-12-test", audit.append) is True
        with owner_engine.begin() as c:
            assert (
                set_retention(c, "ret_probe", "60 days", None, audit.append) is False
            )  # lengthening is free
            assert current_retention(c, "ret_probe") == "60 days"
        assert [a["reduction"] for a in audit] == [False, True, False]
        assert audit[1]["approved_by_user"] == "D-12-test"
        with owner_engine.begin() as c, pytest.raises(ValueError):
            set_retention(c, "ret_probe; DROP TABLE x", "1 day", "D-1", audit.append)
    finally:
        with owner_engine.begin() as c:
            c.execute(text("DROP TABLE IF EXISTS ret_probe"))
