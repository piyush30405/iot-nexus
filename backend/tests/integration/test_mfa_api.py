"""T-IAM-015 (admin MFA, C-6.1) through the real API and PostgreSQL, plus the CLI bootstrap (D-29) and the
conditions P2-1 (no permissions before MFA), P2-2 (enrolment token single-use, short-lived, user-bound),
P2-3 (TOTP replay), P2-10 (recovery codes single use), P2-11 (no secrets in logs)."""

import base64
import uuid
from collections.abc import Callable
from datetime import timedelta

import httpx
import pytest
import structlog.testing
from authkit import APPS, GOOD, api_settings, csrf, login, run, seed_user
from sqlalchemy import Engine, text

from iotnexus.clock import FixedClock
from iotnexus.config import Settings
from iotnexus.identity import totp
from iotnexus.identity.passwords import Passwords, make_hasher
from iotnexus.ops.admin_cli import AdminCliError, create_platform_admin

pytestmark = pytest.mark.integration
Make = Callable[..., httpx.AsyncClient]


@pytest.fixture
def settings(test_settings: Settings, migrated: None) -> Settings:
    return api_settings(test_settings)


def code_for(secret_b32: str, clock: FixedClock, offset_steps: int = 0) -> str:
    secret = base64.b32decode(secret_b32 + "=" * (-len(secret_b32) % 8))
    return totp.hotp(secret, totp.step_of(clock.now()) + offset_steps)


async def enrollment_token(user_id: uuid.UUID) -> str:
    mfa = APPS[0].state.services.mfa
    async with mfa.engine.begin() as conn:
        token: str = await mfa.issue_enrollment_token(conn, user_id)
    return token


async def enrol(c: httpx.AsyncClient, user_id: uuid.UUID, clock: FixedClock) -> tuple[str, list[str]]:
    token = await enrollment_token(user_id)
    r = await c.post("/api/v1/auth/mfa/totp/enroll", json={"enrollment_token": token}, headers=csrf(c))
    assert r.status_code == 200, r.text
    secret = r.json()["secret"]
    r = await c.post(
        "/api/v1/auth/mfa/totp/confirm",
        json={"code": code_for(secret, clock), "enrollment_token": token},
        headers=csrf(c),
    )
    assert r.status_code == 200, r.text
    return secret, r.json()["recovery_codes"]


async def authorized(c: httpx.AsyncClient) -> httpx.Response:
    """A permissioned route: re-auth is gated by MFA completion (any wrong password still proves the gate)."""
    return await c.post("/api/v1/auth/reauth", json={"password": "probe-not-the-password"}, headers=csrf(c))


def test_admin_without_mfa_gets_no_permissions_and_cannot_enrol_with_password_alone(
    settings: Settings, owner_engine: Engine
) -> None:
    email, uid = seed_user(owner_engine, role="org_admin")

    async def scenario(make: Make, clock: FixedClock) -> None:
        c = make()
        body = (await login(c, email)).json()
        assert body["mfa"] == {"required": True, "enrolled": False, "verified": False}
        r = await authorized(c)
        assert r.status_code == 403 and r.json()["error"]["code"] == "mfa_enrollment_required"  # P2-1
        assert (await c.get("/api/v1/auth/mfa")).status_code == 200  # self-service stays reachable
        r = await c.post("/api/v1/auth/mfa/totp/enroll", json={}, headers=csrf(c))
        assert r.status_code == 403 and r.json()["error"]["code"] == "permission_denied"  # D-29
        _, codes = await enrol(c, uid, clock)
        assert len(codes) == 10 and len(set(codes)) == 10
        assert (await authorized(c)).json()["error"]["code"] == "reauth_required"  # gate passed; bad pw
        status = (await c.get("/api/v1/auth/mfa")).json()
        assert status["enrolled"] and status["verified"] and status["recovery_codes_remaining"] == 10

    run(settings, scenario)


def test_enrolment_tokens_are_single_use_short_lived_and_bound_to_their_user(
    settings: Settings, owner_engine: Engine
) -> None:
    a_email, a_id = seed_user(owner_engine, role="org_admin")
    b_email, b_id = seed_user(owner_engine, role="org_admin")

    async def scenario(make: Make, clock: FixedClock) -> None:
        a, b = make(), make()
        await login(a, a_email)
        await login(b, b_email)
        a_token = await enrollment_token(a_id)
        r = await b.post("/api/v1/auth/mfa/totp/enroll", json={"enrollment_token": a_token}, headers=csrf(b))
        assert r.status_code == 403  # bound to user A
        expired = await enrollment_token(b_id)
        clock.advance(timedelta(minutes=31))
        await login(b, b_email)
        r = await b.post("/api/v1/auth/mfa/totp/enroll", json={"enrollment_token": expired}, headers=csrf(b))
        assert r.status_code == 403  # 30-minute lifetime
        await login(a, a_email)
        r = await a.post("/api/v1/auth/mfa/totp/enroll", json={"enrollment_token": a_token}, headers=csrf(a))
        assert r.status_code == 403  # A's first token also expired meanwhile
        _, _ = await enrol(a, a_id, clock)
        with owner_engine.connect() as conn:
            used = conn.execute(
                text("SELECT count(*) FROM mfa_enrollment_tokens WHERE user_id = :u AND used_at IS NOT NULL"),
                {"u": a_id},
            ).scalar()
        assert used == 1  # consumed exactly once

    run(settings, scenario)


def test_login_requires_totp_rotates_session_and_rejects_replay(
    settings: Settings, owner_engine: Engine
) -> None:
    email, uid = seed_user(owner_engine, role="org_admin")

    async def scenario(make: Make, clock: FixedClock) -> None:
        first = make()
        await login(first, email)
        secret, _ = await enrol(first, uid, clock)
        clock.advance(timedelta(seconds=30))
        c = make()
        await login(c, email)
        assert (await authorized(c)).json()["error"]["code"] == "mfa_required"
        before = c.cookies.get("__Host-iotn_session")
        code = code_for(secret, clock)
        r = await c.post("/api/v1/auth/mfa/verify", json={"code": code}, headers=csrf(c))
        assert r.status_code == 200 and r.json()["mfa"]["verified"] is True
        assert c.cookies.get("__Host-iotn_session") != before  # rotated on privilege change
        stale = make()
        stale.cookies.set("__Host-iotn_session", before or "")
        assert (await stale.get("/api/v1/auth/session")).status_code == 401
        assert (await authorized(c)).json()["error"]["code"] == "reauth_required"  # gate passed
        d = make()
        await login(d, email)
        r = await d.post("/api/v1/auth/mfa/verify", json={"code": code}, headers=csrf(d))
        assert r.status_code == 422  # P2-3: the same code (same step) cannot be replayed
        r = await d.post(
            "/api/v1/auth/mfa/verify", json={"code": code_for(secret, clock, -1)}, headers=csrf(d)
        )
        assert r.status_code == 422  # nor an older step
        clock.advance(timedelta(seconds=30))
        r = await d.post("/api/v1/auth/mfa/verify", json={"code": code_for(secret, clock)}, headers=csrf(d))
        assert r.status_code == 200

    run(settings, scenario)


def test_recovery_codes_work_once(settings: Settings, owner_engine: Engine) -> None:
    email, uid = seed_user(owner_engine, role="org_admin")

    async def scenario(make: Make, clock: FixedClock) -> None:
        c = make()
        await login(c, email)
        _, codes = await enrol(c, uid, clock)
        d = make()
        await login(d, email)
        r = await d.post("/api/v1/auth/mfa/verify", json={"recovery_code": codes[0].lower()}, headers=csrf(d))
        assert r.status_code == 200
        e = make()
        await login(e, email)
        r = await e.post("/api/v1/auth/mfa/verify", json={"recovery_code": codes[0]}, headers=csrf(e))
        assert r.status_code == 422  # P2-10: consumed
        assert (await d.get("/api/v1/auth/mfa")).json()["recovery_codes_remaining"] == 9

    run(settings, scenario)


def test_mfa_attempts_are_throttled(settings: Settings, owner_engine: Engine) -> None:
    email, uid = seed_user(owner_engine, role="org_admin")

    async def scenario(make: Make, clock: FixedClock) -> None:
        c = make()
        await login(c, email)
        await enrol(c, uid, clock)
        d = make(ip=f"2001:db8:2::{uuid.uuid4().hex[:4]}")
        await login(d, email)
        codes = []
        for _ in range(7):
            r = await d.post("/api/v1/auth/mfa/verify", json={"code": "000000"}, headers=csrf(d))
            codes.append(r.status_code)
        assert codes[:6] == [422] * 6 and codes[6] == 429

    run(settings, scenario)


def test_reauth_needs_totp_and_required_users_can_replace_but_not_disable(
    settings: Settings, owner_engine: Engine
) -> None:
    email, uid = seed_user(owner_engine, role="org_admin")

    async def scenario(make: Make, clock: FixedClock) -> None:
        c, other = make(), make()
        await login(c, email)
        secret, _ = await enrol(c, uid, clock)
        r = await c.post("/api/v1/auth/reauth", json={"password": GOOD}, headers=csrf(c))
        assert r.status_code == 403  # D-31: TOTP needed as well
        clock.advance(timedelta(seconds=30))
        r = await c.post(
            "/api/v1/auth/reauth",
            json={"password": GOOD, "totp_code": code_for(secret, clock)},
            headers=csrf(c),
        )
        assert r.status_code == 204
        r = await c.delete("/api/v1/auth/mfa", headers=csrf(c))
        assert r.status_code == 409  # mandatory for admins: replace only
        # Replace: needs the re-auth just done; the old factor keeps working until the new one is confirmed.
        await login(other, email)
        clock.advance(timedelta(seconds=30))
        await other.post(
            "/api/v1/auth/mfa/verify", json={"code": code_for(secret, clock)}, headers=csrf(other)
        )
        r = await c.post("/api/v1/auth/mfa/totp/enroll", json={}, headers=csrf(c))
        assert r.status_code == 200
        new_secret = r.json()["secret"]
        r = await c.post(
            "/api/v1/auth/mfa/totp/confirm", json={"code": code_for(new_secret, clock)}, headers=csrf(c)
        )
        assert r.status_code == 200
        assert (await other.get("/api/v1/auth/session")).status_code == 401  # other sessions revoked
        d = make()
        await login(d, email)
        clock.advance(timedelta(seconds=30))
        r = await d.post("/api/v1/auth/mfa/verify", json={"code": code_for(secret, clock)}, headers=csrf(d))
        assert r.status_code == 422  # old authenticator no longer works
        r = await d.post(
            "/api/v1/auth/mfa/verify", json={"code": code_for(new_secret, clock)}, headers=csrf(d)
        )
        assert r.status_code == 200

    run(settings, scenario)


def test_voluntary_mfa_for_non_admins_and_promotion_forces_enrolment(
    settings: Settings, owner_engine: Engine
) -> None:
    email, uid = seed_user(owner_engine, role="analyst")

    async def scenario(make: Make, clock: FixedClock) -> None:
        c = make()
        body = (await login(c, email)).json()
        assert body["mfa"]["required"] is False
        r = await c.post("/api/v1/auth/mfa/totp/enroll", json={}, headers=csrf(c))
        assert r.status_code == 403 and r.json()["error"]["code"] == "reauth_required"
        assert (
            await c.post("/api/v1/auth/reauth", json={"password": GOOD}, headers=csrf(c))
        ).status_code == 204
        r = await c.post("/api/v1/auth/mfa/totp/enroll", json={}, headers=csrf(c))
        secret = r.json()["secret"]
        r = await c.post(
            "/api/v1/auth/mfa/totp/confirm", json={"code": code_for(secret, clock)}, headers=csrf(c)
        )
        assert r.status_code == 200
        clock.advance(timedelta(seconds=30))
        r = await c.post(
            "/api/v1/auth/reauth",
            json={"password": GOOD, "totp_code": code_for(secret, clock)},
            headers=csrf(c),
        )
        assert r.status_code == 204
        assert (
            await c.delete("/api/v1/auth/mfa", headers=csrf(c))
        ).status_code == 204  # optional for analysts

        # Promotion to org_admin mid-session: the very next permissioned request needs enrolment (§2.3).
        with owner_engine.begin() as conn:
            org = conn.execute(
                text("SELECT organization_id FROM iotn_user_memberships(:u)"), {"u": uid}
            ).scalar()
            conn.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org)})
            conn.execute(text("UPDATE memberships SET role = 'org_admin' WHERE user_id = :u"), {"u": uid})
        r = await authorized(c)
        assert r.status_code == 403 and r.json()["error"]["code"] == "mfa_enrollment_required"

    run(settings, scenario)


def test_cli_bootstraps_a_platform_admin_with_totp_and_no_secret_leaks(
    settings: Settings, owner_engine: Engine, platform_engine: Engine
) -> None:
    email = f"root-{uuid.uuid4().hex[:10]}@example.test"
    hasher = Passwords(make_hasher("test", fast_for_tests=True), frozenset({"password1234"}))
    with structlog.testing.capture_logs() as logs:
        result = create_platform_admin(settings, hasher, email, "Root", GOOD)
    with pytest.raises(AdminCliError):
        create_platform_admin(settings, hasher, email, "Root", GOOD)
    with owner_engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT is_platform_admin, secret_enc FROM users "
                "JOIN user_mfa_totp ON user_id = id WHERE id = :u"
            ),
            {"u": result.user_id},
        ).one()
    assert (
        row.is_platform_admin
        and base64.b32decode(result.totp_secret_b32 + "=" * (-len(result.totp_secret_b32) % 8))
        not in row.secret_enc
    )

    async def scenario(make: Make, clock: FixedClock) -> None:
        c = make()
        body = (await login(c, email)).json()
        assert body["user"]["is_platform_admin"] and body["mfa"]["required"] and body["mfa"]["enrolled"]
        assert (await authorized(c)).json()["error"]["code"] == "mfa_required"
        r = await c.post(
            "/api/v1/auth/mfa/verify", json={"code": code_for(result.totp_secret_b32, clock)}, headers=csrf(c)
        )
        assert r.status_code == 200

    with structlog.testing.capture_logs() as api_logs:
        run(settings, scenario)
    with platform_engine.connect() as conn:
        actions = (
            conn.execute(
                text("SELECT action FROM audit_events WHERE target_id = :u OR actor_id = :u"),
                {"u": result.user_id},
            )
            .scalars()
            .all()
        )
    assert "platform.admin_created" in actions and "auth.mfa_verified" in actions
    dumped = repr(logs) + repr(api_logs)
    assert result.totp_secret_b32 not in dumped and all(code not in dumped for code in result.recovery_codes)


def test_successful_mfa_steps_never_lock_a_shared_ip(settings: Settings, owner_engine: Engine) -> None:
    """Regression: good verifications from one IP (an office NAT) must not accumulate on the IP key."""
    email, uid = seed_user(owner_engine, role="org_admin")
    shared_ip = f"2001:db8:3::{uuid.uuid4().hex[:4]}"

    async def scenario(make: Make, clock: FixedClock) -> None:
        first = make(ip=shared_ip)
        await login(first, email)
        secret, _ = await enrol(first, uid, clock)
        for _ in range(12):  # well past the 5 free attempts, all inside one 15-minute window
            clock.advance(timedelta(seconds=30))
            c = make(ip=shared_ip)
            assert (await login(c, email)).status_code == 200
            r = await c.post(
                "/api/v1/auth/mfa/verify", json={"code": code_for(secret, clock)}, headers=csrf(c)
            )
            assert r.status_code == 200, r.text

    run(settings, scenario)
