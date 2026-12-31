"""WP2.6: platform scope (AUTHZ_MODEL §3, D-8), platform-admin invitations, and the CLI resets of D-30 / S-4
(password reset link, MFA reset with a fresh enrolment link, account deactivation), all audited and all
revoking sessions. Synthetic data only (I-1)."""

import base64
import uuid
from collections.abc import Callable
from datetime import timedelta

import httpx
import pytest
from authkit import (
    GOOD,
    T0,
    CapturingMailer,
    add_member,
    add_platform_admin,
    api_settings,
    create_org,
    csrf,
    login,
    run,
    sign_in,
)
from sqlalchemy import Engine, text

from iotnexus.clock import FixedClock
from iotnexus.config import Settings
from iotnexus.identity import totp
from iotnexus.ops.admin_cli import AdminCliError, reset_mfa, reset_password, set_user_status

pytestmark = pytest.mark.integration
Make = Callable[..., httpx.AsyncClient]


@pytest.fixture
def settings(test_settings: Settings, migrated: None) -> Settings:
    return api_settings(test_settings)


def test_platform_admins_manage_org_metadata_but_never_see_tenant_data(
    settings: Settings, owner_engine: Engine, platform_engine: Engine
) -> None:
    root = add_platform_admin(owner_engine)
    org = create_org(owner_engine, "Tenant")
    member = add_member(owner_engine, org, "analyst")
    slug = f"new-{uuid.uuid4().hex[:8]}"

    async def scenario(make: Make, clock: FixedClock) -> None:
        p, m = make(), make()
        await login(p, root.email)
        assert (await p.get("/api/v1/platform/orgs")).json()["error"]["code"] == "mfa_required"
        await sign_in(p, root, clock)
        await sign_in(m, member, clock)
        assert (await m.get("/api/v1/platform/orgs")).status_code == 403  # not a platform admin
        r = await p.post("/api/v1/platform/orgs", json={"name": "New Co", "slug": slug}, headers=csrf(p))
        assert r.status_code == 201 and r.json()["active_members"] == 0
        assert (
            await p.post("/api/v1/platform/orgs", json={"name": "Dup", "slug": slug}, headers=csrf(p))
        ).status_code == 409
        listed = (await p.get("/api/v1/platform/orgs")).json()
        assert any(o["id"] == str(org) and o["active_members"] == 1 for o in listed)
        assert (await p.get(f"/api/v1/orgs/{org}")).status_code == 404  # D-8: no implicit tenant access
        assert (await p.get(f"/api/v1/orgs/{org}/members")).status_code == 404
        r = await p.patch(
            f"/api/v1/platform/orgs/{org}",
            json={"status": "suspended"},
            headers={**csrf(p), "If-Match": '"1"'},
        )
        assert r.status_code == 200 and r.json()["status"] == "suspended"
        assert (await m.get(f"/api/v1/orgs/{org}")).json()["error"]["code"] == "org_suspended"
        r = await p.patch(
            f"/api/v1/platform/orgs/{org}", json={"status": "active"}, headers={**csrf(p), "If-Match": '"1"'}
        )
        assert r.status_code == 412
        r = await p.patch(
            f"/api/v1/platform/orgs/{org}", json={"status": "active"}, headers={**csrf(p), "If-Match": '"2"'}
        )
        assert r.status_code == 200
        assert (await m.get(f"/api/v1/orgs/{org}")).status_code == 200
        health = await p.get("/api/v1/platform/health")
        assert health.status_code == 200 and health.json()["checks"]["database"] == "ok"

    run(settings, scenario, platform=True)
    with platform_engine.connect() as conn:
        actions = (
            conn.execute(
                text("SELECT action FROM audit_events WHERE actor_id = :u ORDER BY occurred_at, id"),
                {"u": root.user_id},
            )
            .scalars()
            .all()
        )
    assert {"org.created", "org.suspended", "org.reactivated"} <= set(actions)


def test_platform_admin_invitation_onboards_the_first_org_admin(
    settings: Settings, owner_engine: Engine
) -> None:
    root = add_platform_admin(owner_engine)
    mailer = CapturingMailer()
    slug = f"fresh-{uuid.uuid4().hex[:8]}"

    async def scenario(make: Make, clock: FixedClock) -> None:
        p = make()
        await sign_in(p, root, clock)
        org = (
            await p.post("/api/v1/platform/orgs", json={"name": "Fresh", "slug": slug}, headers=csrf(p))
        ).json()
        address = f"first-admin-{uuid.uuid4().hex[:8]}@example.test"
        r = await p.post(
            f"/api/v1/platform/orgs/{org['id']}/admin-invitations", json={"email": address}, headers=csrf(p)
        )
        assert r.status_code == 201 and mailer.sent[-1][0] == address
        token = mailer.token_in_last()
        assert token not in r.text
        n = make()
        r = await n.post(
            "/api/v1/invitations/accept", json={"token": token, "display_name": "First", "password": GOOD}
        )
        assert r.status_code == 200 and r.json()["enrollment_token"]
        session = (await n.get("/api/v1/auth/session")).json()
        assert session["memberships"][0]["role"] == "org_admin" and session["mfa"]["required"]

    run(settings, scenario, mailer=mailer, platform=True)


def test_cli_password_reset_link_is_single_use_and_revokes_sessions(
    settings: Settings, owner_engine: Engine
) -> None:
    org = create_org(owner_engine)
    user = add_member(owner_engine, org, "engineer")
    mailer = CapturingMailer()
    new_password = "a freshly reset passphrase"

    async def before(make: Make, clock: FixedClock) -> None:
        c = make()
        await sign_in(c, user, clock)
        SESSIONS.append(c.cookies.get("__Host-iotn_session") or "")

    SESSIONS: list[str] = []
    run(settings, before)
    reset_password(settings, user.email, mailer, now=T0)
    token = mailer.token_in_last()

    async def after(make: Make, clock: FixedClock) -> None:
        old = make()
        old.cookies.set("__Host-iotn_session", SESSIONS[0])
        assert (await old.get("/api/v1/auth/session")).status_code == 401  # revoked at issuance
        c = make()
        r = await c.post("/api/v1/auth/password-reset", json={"token": token, "new_password": "short"})
        assert r.status_code == 422
        r = await c.post("/api/v1/auth/password-reset", json={"token": token, "new_password": new_password})
        assert r.status_code == 204
        r = await c.post("/api/v1/auth/password-reset", json={"token": token, "new_password": new_password})
        assert r.status_code == 404  # single use
        assert (await login(make(), user.email, GOOD)).status_code == 401
        assert (await login(make(), user.email, new_password)).status_code == 200

    run(settings, after)
    with pytest.raises(AdminCliError, match="invalidated"):
        reset_password(
            settings, user.email, CapturingMailer(fail=True), now=T0
        )  # never shows the token instead


def test_cli_mfa_reset_and_account_deactivation(
    settings: Settings, owner_engine: Engine, platform_engine: Engine
) -> None:
    org = create_org(owner_engine)
    admin = add_member(owner_engine, org, "org_admin")
    mailer = CapturingMailer()
    assert reset_mfa(settings, admin.email, mailer, now=T0) is True
    token = mailer.token_in_last()

    async def scenario(make: Make, clock: FixedClock) -> None:
        c = make()
        await login(c, admin.email)
        assert (await c.get(f"/api/v1/orgs/{org}")).json()["error"]["code"] == "mfa_enrollment_required"
        r = await c.post("/api/v1/auth/mfa/totp/enroll", json={"enrollment_token": token}, headers=csrf(c))
        secret = r.json()["secret"]
        seed = base64.b32decode(secret + "=" * (-len(secret) % 8))
        r = await c.post(
            "/api/v1/auth/mfa/totp/confirm",
            json={"code": totp.hotp(seed, totp.step_of(clock.now())), "enrollment_token": token},
            headers=csrf(c),
        )
        assert r.status_code == 200
        assert (await c.get(f"/api/v1/orgs/{org}")).status_code == 200
        SAVED.append(c.cookies.get("__Host-iotn_session") or "")
        clock.advance(timedelta(seconds=1))

    SAVED: list[str] = []
    run(settings, scenario)
    set_user_status(settings, admin.email, "deactivated")

    async def deactivated(make: Make, clock: FixedClock) -> None:
        old = make()
        old.cookies.set("__Host-iotn_session", SAVED[0])
        assert (await old.get("/api/v1/auth/session")).status_code == 401
        assert (await login(make(), admin.email)).json()["error"]["code"] == "invalid_credentials"

    run(settings, deactivated)
    with pytest.raises(AdminCliError):
        set_user_status(settings, admin.email, "deactivated")
    set_user_status(settings, admin.email, "active")

    async def reactivated(make: Make, clock: FixedClock) -> None:
        assert (await login(make(), admin.email)).status_code == 200

    run(settings, reactivated)
    with platform_engine.connect() as conn:  # org-less rows: platform pool only (D-28)
        actions = set(
            conn.execute(
                text("SELECT action FROM audit_events WHERE target_id = :u AND actor_type = 'cli'"),
                {"u": admin.user_id},
            ).scalars()
        )
    assert {"auth.mfa_reset", "user.deactivated", "user.reactivated"} <= actions
