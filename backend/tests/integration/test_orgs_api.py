"""WP2.4 through the real API: T-ORG-001 (view), T-ORG-002 (update + optimistic locking), T-ORG-004
(escalation rules incl. last admin under concurrency), T-IAM-004 (forged org id), T-ORG-005 (audit),
A-2 (suspended org), deactivation revoking sessions, and D-29 promotion e-mail. Synthetic data only (I-1)."""

import asyncio
import uuid
from collections.abc import Callable

import httpx
import pytest
from authkit import (
    CapturingMailer,
    add_member,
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

pytestmark = pytest.mark.integration
Make = Callable[..., httpx.AsyncClient]


@pytest.fixture
def settings(test_settings: Settings, migrated: None) -> Settings:
    return api_settings(test_settings)


def h(client: httpx.AsyncClient, version: int | None = None) -> dict[str, str]:
    headers = csrf(client)
    if version is not None:
        headers["If-Match"] = f'"{version}"'
    return headers


def test_members_view_their_org_and_only_admins_update_it(settings: Settings, owner_engine: Engine) -> None:
    org = create_org(owner_engine, "Acme")
    admin, analyst = add_member(owner_engine, org, "org_admin"), add_member(owner_engine, org, "analyst")

    async def scenario(make: Make, clock: FixedClock) -> None:
        a, b = make(), make()
        await sign_in(a, admin, clock)
        await sign_in(b, analyst, clock)
        r = await b.get(f"/api/v1/orgs/{org}")
        assert r.status_code == 200 and r.json()["name"] == "Acme" and r.headers["etag"] == '"1"'  # T-ORG-001
        r = await b.patch(f"/api/v1/orgs/{org}", json={"name": "Hacked"}, headers=h(b, 1))
        assert r.status_code == 403 and r.json()["error"]["code"] == "permission_denied"
        r = await a.patch(f"/api/v1/orgs/{org}", json={"name": "Acme Ltd"}, headers=h(a))
        assert r.status_code == 422  # If-Match required
        r = await a.patch(f"/api/v1/orgs/{org}", json={"name": "Acme Ltd"}, headers=h(a, 1))
        assert r.status_code == 200 and r.json()["version"] == 2  # T-ORG-002
        r = await a.patch(f"/api/v1/orgs/{org}", json={"name": "Lost update"}, headers=h(a, 1))
        assert r.status_code == 412 and r.json()["error"]["code"] == "version_mismatch"
        r = await b.get(f"/api/v1/orgs/{org}/members", params={"limit": 1})
        page = r.json()
        assert r.status_code == 200 and len(page["items"]) == 1 and page["next_cursor"]
        r = await b.get(f"/api/v1/orgs/{org}/members", params={"limit": 1, "cursor": page["next_cursor"]})
        assert len(r.json()["items"]) == 1 and r.json()["next_cursor"] is None
        assert {"password_hash", "token_hash"}.isdisjoint(r.text)

    run(settings, scenario)


def test_forged_or_foreign_org_ids_are_not_found(settings: Settings, owner_engine: Engine) -> None:
    mine, theirs = create_org(owner_engine), create_org(owner_engine)
    me = add_member(owner_engine, mine, "org_admin")
    them = add_member(owner_engine, theirs, "analyst")

    async def scenario(make: Make, clock: FixedClock) -> None:
        c = make()
        await sign_in(c, me, clock)
        for org_id in (theirs, uuid.uuid4()):  # T-IAM-004: same answer for foreign and nonexistent
            r = await c.get(f"/api/v1/orgs/{org_id}")
            assert r.status_code == 404 and r.json()["error"]["code"] == "resource_not_found"
            r = await c.patch(
                f"/api/v1/orgs/{org_id}/members/{them.membership_id}",
                json={"role": "engineer"},
                headers=h(c, 1),
            )
            assert r.status_code == 404
        # Own org, other tenant's membership id (IDOR): not found, never modified.
        r = await c.patch(
            f"/api/v1/orgs/{mine}/members/{them.membership_id}", json={"role": "engineer"}, headers=h(c, 1)
        )
        assert r.status_code == 404
        assert (await c.get("/api/v1/orgs/not-a-uuid")).status_code == 422

    run(settings, scenario)
    with owner_engine.begin() as conn:
        conn.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(theirs)})
        assert (
            conn.execute(
                text("SELECT role FROM memberships WHERE id = :m"), {"m": them.membership_id}
            ).scalar()
            == "analyst"
        )


def test_escalation_rules(settings: Settings, owner_engine: Engine) -> None:
    org = create_org(owner_engine)
    admin = add_member(owner_engine, org, "org_admin")
    engineer = add_member(owner_engine, org, "engineer")
    analyst = add_member(owner_engine, org, "analyst")

    async def scenario(make: Make, clock: FixedClock) -> None:
        a, e = make(), make()
        await sign_in(a, admin, clock)
        await sign_in(e, engineer, clock)
        base = f"/api/v1/orgs/{org}/members"
        r = await e.patch(f"{base}/{analyst.membership_id}", json={"role": "operator"}, headers=h(e, 1))
        assert r.status_code == 403  # rule 1: needs member.update_role
        r = await e.patch(f"{base}/{engineer.membership_id}", json={"role": "org_admin"}, headers=h(e, 1))
        assert r.status_code == 403  # no self-promotion
        r = await a.patch(
            f"{base}/{analyst.membership_id}", json={"is_platform_admin": True}, headers=h(a, 1)
        )
        assert r.status_code == 422  # rule 3: no API field for the platform flag
        r = await a.patch(
            f"{base}/{analyst.membership_id}", json={"role": "operator", "status": "active"}, headers=h(a, 1)
        )
        assert r.status_code == 422  # one change at a time
        r = await a.patch(f"{base}/{analyst.membership_id}", json={"role": "operator"}, headers=h(a, 1))
        assert r.status_code == 200 and r.json()["role"] == "operator" and r.json()["version"] == 2
        # rule 4: the only admin can neither step down nor be removed; self-deactivation is refused.
        r = await a.patch(f"{base}/{admin.membership_id}", json={"role": "analyst"}, headers=h(a, 1))
        assert r.status_code == 409 and r.json()["error"]["code"] == "last_admin"
        r = await a.patch(f"{base}/{admin.membership_id}", json={"status": "deactivated"}, headers=h(a, 1))
        assert r.status_code == 403

    run(settings, scenario)


def test_last_admin_rule_holds_under_concurrent_demotions(settings: Settings, owner_engine: Engine) -> None:
    org = create_org(owner_engine)
    one, two = add_member(owner_engine, org, "org_admin"), add_member(owner_engine, org, "org_admin")

    async def scenario(make: Make, clock: FixedClock) -> None:
        a, b = make(), make()
        await sign_in(a, one, clock)
        await sign_in(b, two, clock)
        base = f"/api/v1/orgs/{org}/members"
        results = await asyncio.gather(
            a.patch(f"{base}/{one.membership_id}", json={"role": "analyst"}, headers=h(a, 1)),
            b.patch(f"{base}/{two.membership_id}", json={"role": "analyst"}, headers=h(b, 1)),
        )
        assert sorted(r.status_code for r in results) == [200, 409]

    run(settings, scenario)
    with owner_engine.begin() as conn:
        conn.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org)})
        admins = conn.execute(text("SELECT count(*) FROM memberships WHERE role = 'org_admin'")).scalar()
    assert admins == 1


def test_deactivation_revokes_sessions_and_is_audited(settings: Settings, owner_engine: Engine) -> None:
    org = create_org(owner_engine)
    admin, member = add_member(owner_engine, org, "org_admin"), add_member(owner_engine, org, "engineer")

    async def scenario(make: Make, clock: FixedClock) -> None:
        a, m = make(), make()
        await sign_in(a, admin, clock)
        await sign_in(m, member, clock)
        assert (await m.get(f"/api/v1/orgs/{org}")).status_code == 200
        r = await a.patch(
            f"/api/v1/orgs/{org}/members/{member.membership_id}",
            json={"status": "deactivated"},
            headers=h(a, 1),
        )
        assert r.status_code == 200 and r.json()["status"] == "deactivated"
        assert (await m.get("/api/v1/auth/session")).status_code == 401  # sessions revoked
        await login(m, member.email)
        assert (await m.get(f"/api/v1/orgs/{org}")).status_code == 404  # no longer a member

    run(settings, scenario)
    with owner_engine.begin() as conn:  # T-ORG-005: visible in the org's own audit log
        conn.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org)})
        actions = (
            conn.execute(
                text("SELECT action FROM audit_events WHERE organization_id = :o AND target_id = :t"),
                {"o": org, "t": member.membership_id},
            )
            .scalars()
            .all()
        )
    assert actions == ["member.deactivated"]


def test_suspended_org_denies_its_members(settings: Settings, owner_engine: Engine) -> None:
    org = create_org(owner_engine)
    member = add_member(owner_engine, org, "analyst")
    with owner_engine.begin() as conn:
        conn.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org)})
        conn.execute(text("UPDATE organizations SET status = 'suspended' WHERE id = :o"), {"o": org})

    async def scenario(make: Make, clock: FixedClock) -> None:
        c = make()
        await sign_in(c, member, clock)
        r = await c.get(f"/api/v1/orgs/{org}")
        assert r.status_code == 403 and r.json()["error"]["code"] == "org_suspended"  # A-2

    run(settings, scenario)


def test_promotion_emails_an_enrolment_link_that_unlocks_admin_access(
    settings: Settings, owner_engine: Engine
) -> None:
    org = create_org(owner_engine)
    admin, analyst = add_member(owner_engine, org, "org_admin"), add_member(owner_engine, org, "analyst")
    mailer = CapturingMailer()

    async def scenario(make: Make, clock: FixedClock) -> None:
        a, p = make(), make()
        await sign_in(a, admin, clock)
        await sign_in(p, analyst, clock)
        r = await a.patch(
            f"/api/v1/orgs/{org}/members/{analyst.membership_id}", json={"role": "org_admin"}, headers=h(a, 1)
        )
        assert r.status_code == 200
        assert (
            len(mailer.sent) == 1
            and mailer.sent[0][0] == analyst.email
            and mailer.sent[0][3] == "mfa_enrollment"
        )
        r = await p.get(f"/api/v1/orgs/{org}")
        assert r.status_code == 403 and r.json()["error"]["code"] == "mfa_enrollment_required"  # P2-1
        token = mailer.token_in_last()
        r = await p.post("/api/v1/auth/mfa/totp/enroll", json={"enrollment_token": token}, headers=csrf(p))
        secret = r.json()["secret"]
        import base64

        seed = base64.b32decode(secret + "=" * (-len(secret) % 8))
        code = totp.hotp(seed, totp.step_of(clock.now()))
        r = await p.post(
            "/api/v1/auth/mfa/totp/confirm", json={"code": code, "enrollment_token": token}, headers=csrf(p)
        )
        assert r.status_code == 200
        assert (await p.get(f"/api/v1/orgs/{org}")).status_code == 200

    run(settings, scenario, mailer=mailer)
