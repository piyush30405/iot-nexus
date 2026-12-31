"""WP2.1 schema security: T-IAM-003 / T-IAM-012 on the real schema, T-IAM-013 (pooling), grants (F-6,
P2-6, P2-7, P2-11), definer functions (D-27, P2-4) and the org-less audit policy (D-28).

Synthetic data only, in iotn_test_main (I-1). Each test creates its own orgs and users with unique ids.
"""

import asyncio
import uuid
from dataclasses import dataclass

import pytest
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import DBAPIError, ProgrammingError
from sqlalchemy.ext.asyncio import create_async_engine

from iotnexus.config import Settings
from iotnexus.db.grants_catalog import (
    CREDENTIAL_TABLES,
    definer_functions,
    find_definer_violations,
    find_grant_violations,
)
from iotnexus.db.rls_catalog import find_rls_violations, tables_visible_without_context, tenant_tables
from iotnexus.db.tenancy import tenant_transaction

pytestmark = pytest.mark.integration

HASH = "$argon2id$v=19$m=19456,t=2,p=1$c2FsdHNhbHQ$aGFzaGhhc2hoYXNoaGFzaA"


@dataclass(frozen=True)
class Tenant:
    org_id: uuid.UUID
    admin_id: uuid.UUID
    membership_id: uuid.UUID


def set_org(c: Connection, org_id: uuid.UUID) -> None:
    c.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_id)})


def make_user(c: Connection, label: str) -> uuid.UUID:
    return c.execute(
        text("INSERT INTO users (email, display_name, password_hash) VALUES (:e, :n, :h) RETURNING id"),
        {"e": f"{label}-{uuid.uuid4().hex[:10]}@example.test", "n": label, "h": HASH},
    ).scalar_one()


def make_tenant(owner_engine: Engine, label: str) -> Tenant:
    """Seed as iotn_owner (subject to FORCE RLS), setting the org context exactly like the app does."""
    org_id = uuid.uuid4()
    with owner_engine.begin() as c:
        admin_id = make_user(c, f"{label}-admin")
        set_org(c, org_id)
        c.execute(
            text("INSERT INTO organizations (id, name, slug) VALUES (:i, :n, :s)"),
            {"i": org_id, "n": f"Org {label}", "s": f"{label}-{org_id.hex[:12]}"},
        )
        membership_id = c.execute(
            text(
                "INSERT INTO memberships (organization_id, user_id, role) VALUES (:o, :u, 'org_admin') "
                "RETURNING id"
            ),
            {"o": org_id, "u": admin_id},
        ).scalar_one()
        c.execute(
            text(
                "INSERT INTO invitations (organization_id, email, role, token_hash, invited_by, expires_at) "
                "VALUES (:o, :e, 'analyst', :h, :u, now() + interval '72 hours')"
            ),
            {
                "o": org_id,
                "e": f"invitee-{org_id.hex[:8]}@example.test",
                "h": uuid.uuid4().bytes * 2,
                "u": admin_id,
            },
        )
        c.execute(
            text(
                "INSERT INTO audit_events (organization_id, actor_type, actor_id, action) "
                "VALUES (:o, 'user', :u, 'org.created')"
            ),
            {"o": org_id, "u": admin_id},
        )
    return Tenant(org_id, admin_id, membership_id)


def test_catalogue_covers_every_tenant_table_with_force_rls(owner_engine: Engine, migrated: None) -> None:
    with owner_engine.connect() as c:
        tables = tenant_tables(c)
        assert {"organizations", "memberships", "invitations", "audit_events"} <= set(tables)
        assert find_rls_violations(c) == []  # T-IAM-003


def test_app_role_without_context_sees_no_tenant_rows(
    owner_engine: Engine, app_engine: Engine, migrated: None
) -> None:
    make_tenant(owner_engine, "t012")
    with owner_engine.connect() as c:
        tables = tenant_tables(c)
    with app_engine.connect() as c:
        assert tables_visible_without_context(c, tables) == []  # T-IAM-012


def test_app_role_sees_and_writes_only_its_current_org(
    owner_engine: Engine, app_engine: Engine, migrated: None
) -> None:
    a, b = make_tenant(owner_engine, "isoa"), make_tenant(owner_engine, "isob")
    with app_engine.begin() as c:
        set_org(c, a.org_id)
        orgs = c.execute(text("SELECT id FROM organizations")).scalars().all()
        assert orgs == [a.org_id]
        assert (
            c.execute(
                text("SELECT count(*) FROM memberships WHERE organization_id = :b"), {"b": b.org_id}
            ).scalar()
            == 0
        )
        assert (
            c.execute(
                text("SELECT count(*) FROM invitations WHERE organization_id = :b"), {"b": b.org_id}
            ).scalar()
            == 0
        )
        # Updating another tenant's row silently matches nothing (RLS), never succeeds.
        updated = c.execute(
            text("UPDATE memberships SET role = 'analyst' WHERE id = :m"), {"m": b.membership_id}
        ).rowcount
        assert updated == 0
    with app_engine.begin() as c:
        set_org(c, a.org_id)
        with pytest.raises(ProgrammingError, match="row-level security"):
            c.execute(
                text("INSERT INTO memberships (organization_id, user_id, role) VALUES (:o, :u, 'analyst')"),
                {"o": b.org_id, "u": a.admin_id},
            )


def test_all_credential_tables_exist_and_grants_are_least_privilege(
    owner_engine: Engine, migrated: None
) -> None:
    with owner_engine.connect() as c:
        for table in (*CREDENTIAL_TABLES, "users", "audit_events"):
            assert c.execute(text("SELECT to_regclass(:t)"), {"t": table}).scalar() is not None, table
        assert find_grant_violations(c) == []


def test_platform_role_cannot_read_secrets(
    platform_engine: Engine, owner_engine: Engine, migrated: None
) -> None:
    make_tenant(owner_engine, "plat")
    with platform_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM organizations")).scalar() >= 1  # BYPASSRLS metadata
        for stmt in (
            "SELECT password_hash FROM users LIMIT 1",
            "SELECT token_hash FROM invitations LIMIT 1",
            "SELECT token_hash FROM user_sessions LIMIT 1",
            "SELECT secret_enc FROM user_mfa_totp LIMIT 1",
            "SELECT code_hmac FROM user_recovery_codes LIMIT 1",
            "SELECT count(*) FROM auth_throttle",
        ):
            with pytest.raises(ProgrammingError, match="permission denied"):
                c.execute(text(stmt))
            c.rollback()


def test_app_role_cannot_make_platform_admins_or_change_account_status(
    app_engine: Engine, owner_engine: Engine, migrated: None
) -> None:
    with owner_engine.begin() as c:
        uid = make_user(c, "noesc")
    for stmt, params in (
        ("UPDATE users SET is_platform_admin = true WHERE id = :u", {"u": uid}),
        ("UPDATE users SET status = 'deactivated' WHERE id = :u", {"u": uid}),
        (
            "INSERT INTO users (email, display_name, password_hash, is_platform_admin) "
            "VALUES ('x@example.test', 'x', :h, true)",
            {"h": HASH},
        ),
    ):
        with app_engine.begin() as c, pytest.raises(ProgrammingError, match="permission denied"):
            c.execute(text(stmt), params)


def test_audit_log_is_append_only_and_org_less_rows_are_insert_only(
    app_engine: Engine, owner_engine: Engine, platform_engine: Engine, migrated: None
) -> None:
    a = make_tenant(owner_engine, "aud")
    marker = uuid.uuid4()
    with app_engine.begin() as c:  # D-28: org-less event, inserted without any org context
        c.execute(
            text(
                "INSERT INTO audit_events (actor_type, action, target_id) "
                "VALUES ('anonymous', 'auth.login_failed', :m)"
            ),
            {"m": marker},
        )
    with app_engine.begin() as c:
        set_org(c, a.org_id)
        assert (
            c.execute(text("SELECT count(*) FROM audit_events WHERE target_id = :m"), {"m": marker}).scalar()
            == 0
        )
        assert c.execute(text("SELECT count(*) FROM audit_events")).scalar() >= 1  # own org's rows
    with platform_engine.connect() as c:
        assert (
            c.execute(text("SELECT count(*) FROM audit_events WHERE target_id = :m"), {"m": marker}).scalar()
            == 1
        )
    for stmt in (
        "UPDATE audit_events SET action = 'x.y'",
        "DELETE FROM audit_events",
        "TRUNCATE audit_events",
    ):
        with app_engine.begin() as c, pytest.raises(ProgrammingError, match="permission denied"):
            set_org(c, a.org_id)
            c.execute(text(stmt))
    with app_engine.begin() as c, pytest.raises(ProgrammingError, match="row-level security"):
        set_org(c, a.org_id)  # a tenant context cannot write another tenant's audit row
        c.execute(
            text(
                "INSERT INTO audit_events (organization_id, actor_type, action) VALUES (:o, 'system', 'x.y')"
            ),
            {"o": uuid.uuid4()},
        )


def test_definer_functions_are_safe_and_return_only_the_callers_rows(
    app_engine: Engine, owner_engine: Engine, platform_engine: Engine, migrated: None
) -> None:
    a, b = make_tenant(owner_engine, "defa"), make_tenant(owner_engine, "defb")
    with owner_engine.begin() as c:  # a's admin is also an analyst in b
        set_org(c, b.org_id)
        c.execute(
            text("INSERT INTO memberships (organization_id, user_id, role) VALUES (:o, :u, 'analyst')"),
            {"o": b.org_id, "u": a.admin_id},
        )
    with owner_engine.connect() as c:
        assert set(definer_functions(c)) == {
            "iotn_user_memberships(uuid)",
            "iotn_membership_for(uuid,uuid)",
            "iotn_invitation_by_token_hash(bytea)",
        }
        assert find_definer_violations(c) == []
    with app_engine.connect() as c:  # no org context needed: that is the point of S-1
        rows = c.execute(
            text("SELECT organization_id, role FROM iotn_user_memberships(:u)"), {"u": a.admin_id}
        ).all()
        assert {(r.organization_id, r.role) for r in rows} == {(a.org_id, "org_admin"), (b.org_id, "analyst")}
        assert (
            c.execute(
                text("SELECT * FROM iotn_membership_for(:u, :o)"), {"u": b.admin_id, "o": a.org_id}
            ).all()
            == []
        )
        assert (
            c.execute(
                text("SELECT role FROM iotn_membership_for(:u, :o)"), {"u": a.admin_id, "o": a.org_id}
            ).scalar()
            == "org_admin"
        )
        assert (
            c.execute(text("SELECT * FROM iotn_invitation_by_token_hash(:h)"), {"h": b"\x00" * 32}).all()
            == []
        )
        assert c.execute(text("SELECT * FROM iotn_invitation_by_token_hash(:h)"), {"h": b"short"}).all() == []
    with platform_engine.connect() as c, pytest.raises(ProgrammingError, match="permission denied"):
        c.execute(text("SELECT * FROM iotn_user_memberships(:u)"), {"u": a.admin_id})


def test_deactivated_membership_is_not_returned(
    app_engine: Engine, owner_engine: Engine, migrated: None
) -> None:
    a = make_tenant(owner_engine, "deact")
    with app_engine.begin() as c:
        set_org(c, a.org_id)
        c.execute(text("UPDATE memberships SET status = 'deactivated' WHERE id = :m"), {"m": a.membership_id})
    with app_engine.connect() as c:
        assert (
            c.execute(
                text("SELECT * FROM iotn_membership_for(:u, :o)"), {"u": a.admin_id, "o": a.org_id}
            ).all()
            == []
        )


def test_pooled_connections_never_leak_context_under_interleaving(
    test_settings: Settings, owner_engine: Engine, migrated: None
) -> None:
    """T-IAM-013: pool of 2, 40 interleaved transactions for two orgs, plus rollbacks in between."""
    a, b = make_tenant(owner_engine, "poola"), make_tenant(owner_engine, "poolb")

    async def run() -> list[str]:
        engine = create_async_engine(
            test_settings.database_url("app"), pool_size=2, max_overflow=0, pool_reset_on_return="rollback"
        )
        problems: list[str] = []

        async def one(org: Tenant, other: Tenant, i: int) -> None:
            try:
                async with tenant_transaction(engine, org.org_id) as conn:
                    seen = set(
                        (await conn.execute(text("SELECT organization_id FROM memberships"))).scalars()
                    )
                    await asyncio.sleep(0)  # yield so the other org's transaction interleaves
                    if seen != {org.org_id}:
                        problems.append(f"{i}: saw {seen}")
                    if i % 5 == 0:
                        raise RuntimeError("rollback")
            except RuntimeError:
                pass
            async with engine.connect() as conn:  # a fresh checkout carries no context
                if (await conn.execute(text("SELECT count(*) FROM memberships"))).scalar():
                    problems.append(f"{i}: context survived on the pool")

        try:
            await asyncio.gather(*(one(a, b, i) if i % 2 else one(b, a, i) for i in range(40)))
        finally:
            await engine.dispose()
        return problems

    assert asyncio.run(run()) == []


def test_invalid_role_and_slug_values_are_rejected(owner_engine: Engine, migrated: None) -> None:
    org_id = uuid.uuid4()
    with owner_engine.begin() as c, pytest.raises(DBAPIError, match="check constraint"):
        set_org(c, org_id)
        c.execute(
            text("INSERT INTO organizations (id, name, slug) VALUES (:i, 'X', 'Bad Slug!')"), {"i": org_id}
        )
