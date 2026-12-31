"""WP2.2 integration through the real API and PostgreSQL:
T-IAM-001 (401 without session), T-IAM-007 (session lifecycle), T-IAM-009 (throttle, no enumeration),
T-IAM-011 (CSRF / Origin), T-IAM-016 (two api instances, shared fail-closed throttle), T-IAM-008 (audit),
T-OPS-003 (no secrets in logs). Synthetic users only, in iotn_test_main (I-1).
"""

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
import structlog.testing
from pydantic import SecretStr
from sqlalchemy import Engine, text

from iotnexus.api.app import create_app
from iotnexus.clock import FixedClock
from iotnexus.config import Settings
from iotnexus.db.engine import create_engine_for
from iotnexus.identity.passwords import Passwords, make_hasher

pytestmark = pytest.mark.integration

ORIGIN = "http://localhost:5173"
GOOD = "correct horse battery staple"
KEY_A = "dGVzdC1rZXktYS0wMTIzNDU2Nzg5YWJjZGVmZ2hpams"  # fake, test-only
KEY_B = "dGVzdC1rZXktYi0wMTIzNDU2Nzg5YWJjZGVmZ2hpams"  # fake, test-only
PASSWORDS = Passwords(make_hasher("test", fast_for_tests=True), frozenset({"password1234"}))
T0 = datetime(2026, 12, 31, 9, 0, tzinfo=UTC)


def api_settings(base: Settings, **kw: Any) -> Settings:
    values: dict[str, Any] = {
        **base.model_dump(),
        "data_key": SecretStr(KEY_A),
        "session_key": SecretStr(KEY_B),
        "public_origin": ORIGIN,
        "db_app_password": base.db_app_password,
        "db_owner_password": base.db_owner_password,
    }
    values.update(kw)
    return Settings(**values)


def seed_user(
    owner_engine: Engine, *, role: str | None = "analyst", password: str = GOOD
) -> tuple[str, uuid.UUID]:
    email = f"user-{uuid.uuid4().hex[:12]}@example.test"
    org_id = uuid.uuid4()
    with owner_engine.begin() as c:
        uid = c.execute(
            text(
                "INSERT INTO users (email, display_name, password_hash) "
                "VALUES (:e, 'Test User', :h) RETURNING id"
            ),
            {"e": email, "h": PASSWORDS.hash(password)},
        ).scalar_one()
        if role:
            c.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_id)})
            c.execute(
                text("INSERT INTO organizations (id, name, slug) VALUES (:i, 'Org', :s)"),
                {"i": org_id, "s": f"o-{org_id.hex[:12]}"},
            )
            c.execute(
                text("INSERT INTO memberships (organization_id, user_id, role) VALUES (:o, :u, :r)"),
                {"o": org_id, "u": uid, "r": role},
            )
    return email, uid


Scenario = Callable[[Callable[..., httpx.AsyncClient], FixedClock], Awaitable[None]]


def run(settings: Settings, scenario: Scenario, *, instances: int = 1) -> None:
    """Run `scenario(make_client, clock)` against fresh app instances, each with its own engine and pool."""

    async def main() -> None:
        clock = FixedClock(T0)
        engines = [create_engine_for(settings, "app") for _ in range(instances)]
        apps = [create_app(settings, "api", e, clock=clock, passwords=PASSWORDS) for e in engines]
        clients: list[httpx.AsyncClient] = []
        # Each run gets its own documentation-range client IP, so per-IP throttle state never leaks between
        # tests that share the database.
        client_ip = f"2001:db8::{uuid.uuid4().hex[:4]}:{uuid.uuid4().hex[:4]}"

        def make_client(instance: int = 0, ip: str | None = None, **kw: Any) -> httpx.AsyncClient:
            headers = {"Origin": ORIGIN, **kw.pop("headers", {})}
            client = httpx.AsyncClient(
                transport=httpx.ASGITransport(app=apps[instance], client=(ip or client_ip, 50000)),
                base_url="https://testserver",
                headers=headers,
                **kw,
            )
            clients.append(client)
            return client

        try:
            await scenario(make_client, clock)
        finally:
            for c in clients:
                await c.aclose()
            for e in engines:
                await e.dispose()

    asyncio.run(main())


async def login(client: httpx.AsyncClient, email: str, password: str = GOOD) -> httpx.Response:
    return await client.post("/api/v1/auth/login", json={"email": email, "password": password})


def csrf(client: httpx.AsyncClient) -> dict[str, str]:
    return {"X-CSRF-Token": client.cookies.get("__Host-iotn_csrf") or ""}


@pytest.fixture
def settings(test_settings: Settings, migrated: None) -> Settings:
    return api_settings(test_settings)


def test_protected_routes_need_a_session(settings: Settings) -> None:
    async def scenario(make: Callable[..., httpx.AsyncClient], clock: FixedClock) -> None:
        c = make()
        r = await c.get("/api/v1/auth/session")
        assert r.status_code == 401 and r.json()["error"]["code"] == "not_authenticated"
        forged = make()
        forged.cookies.set("__Host-iotn_session", "x" * 43)
        r = await forged.get("/api/v1/auth/session")
        assert r.status_code == 401

    run(settings, scenario)


def test_login_sets_hardened_cookies_and_returns_the_session(
    settings: Settings, owner_engine: Engine
) -> None:
    email, uid = seed_user(owner_engine, role="org_admin")

    async def scenario(make: Callable[..., httpx.AsyncClient], clock: FixedClock) -> None:
        c = make()
        r = await login(c, email.upper())  # e-mail is case-insensitive
        assert r.status_code == 200, r.text
        cookies = r.headers.get_list("set-cookie")
        session_cookie = next(h for h in cookies if h.startswith("__Host-iotn_session="))
        csrf_cookie = next(h for h in cookies if h.startswith("__Host-iotn_csrf="))
        for flag in ("HttpOnly", "Secure", "SameSite=lax", "Path=/"):
            assert flag.lower() in session_cookie.lower()
        assert "httponly" not in csrf_cookie.lower() and "secure" in csrf_cookie.lower()
        assert "domain=" not in session_cookie.lower()
        assert r.headers["cache-control"] == "no-store"
        body = r.json()
        assert body["user"]["id"] == str(uid) and body["csrf_token"] == c.cookies.get("__Host-iotn_csrf")
        assert body["memberships"][0]["role"] == "org_admin"
        assert "member.update_role" in body["memberships"][0]["permissions"]
        assert body["mfa"] == {"required": True, "enrolled": False, "verified": False}
        assert "password" not in r.text.lower().replace("password_", "")
        r = await c.get("/api/v1/auth/session")
        assert r.status_code == 200 and r.json()["user"]["email"] == email

    run(settings, scenario)


def test_failures_are_indistinguishable_and_never_create_sessions(
    settings: Settings, owner_engine: Engine
) -> None:
    email, uid = seed_user(owner_engine)
    gone, gone_id = seed_user(owner_engine)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE users SET status = 'deactivated' WHERE id = :u"), {"u": gone_id})

    async def scenario(make: Callable[..., httpx.AsyncClient], clock: FixedClock) -> None:
        c = make()
        bodies = []
        for e, pw in (
            (email, "wrong password!!"),
            (f"nobody-{uuid.uuid4().hex}@example.test", GOOD),
            (gone, GOOD),
        ):
            r = await login(c, e, pw)
            assert r.status_code == 401
            err = r.json()["error"]
            bodies.append((err["code"], err["message"]))
            assert "set-cookie" not in r.headers
        assert len(set(bodies)) == 1 and bodies[0][0] == "invalid_credentials"

    run(settings, scenario)
    with owner_engine.connect() as c:
        assert (
            c.execute(
                text("SELECT count(*) FROM user_sessions WHERE user_id IN (:a, :b)"), {"a": uid, "b": gone_id}
            ).scalar()
            == 0
        )


def test_unsafe_requests_need_origin_and_a_session_bound_csrf_token(
    settings: Settings, owner_engine: Engine
) -> None:
    email, _ = seed_user(owner_engine)
    other, _ = seed_user(owner_engine)

    async def scenario(make: Callable[..., httpx.AsyncClient], clock: FixedClock) -> None:
        bare = make(headers={"Origin": "https://evil.example"})
        r = await login(bare, email)
        assert r.status_code == 403 and r.json()["error"]["code"] == "origin_not_allowed"
        no_origin = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=bare._transport.app),  # type: ignore[attr-defined]
            base_url="https://testserver",
        )
        try:
            assert (await login(no_origin, email)).status_code == 403
        finally:
            await no_origin.aclose()

        c, d = make(), make()
        assert (await login(c, email)).status_code == 200
        assert (await login(d, other)).status_code == 200
        r = await c.post("/api/v1/auth/logout")
        assert r.status_code == 403 and r.json()["error"]["code"] == "csrf_failed"
        r = await c.post("/api/v1/auth/logout", headers={"X-CSRF-Token": "forged"})
        assert r.status_code == 403
        r = await c.post("/api/v1/auth/logout", headers=csrf(d))  # another session's valid token
        assert r.status_code == 403
        r = await c.post("/api/v1/auth/logout", headers={**csrf(c), "Origin": "https://evil.example"})
        assert r.status_code == 403 and r.json()["error"]["code"] == "origin_not_allowed"
        r = await c.post("/api/v1/auth/logout", headers=csrf(c))
        assert r.status_code == 204
        assert (await c.get("/api/v1/auth/session")).status_code == 401

    run(settings, scenario)


def test_session_lifecycle_idle_absolute_logout_and_fixation(
    settings: Settings, owner_engine: Engine
) -> None:
    email, _ = seed_user(owner_engine)

    async def scenario(make: Callable[..., httpx.AsyncClient], clock: FixedClock) -> None:
        c = make()
        await login(c, email)
        first = c.cookies.get("__Host-iotn_session")
        await login(c, email)  # a new login always issues a new token (no fixation)
        assert c.cookies.get("__Host-iotn_session") != first
        # Idle timeout 30 min, sliding with activity.
        for _ in range(4):
            clock.advance(timedelta(minutes=25))
            assert (await c.get("/api/v1/auth/session")).status_code == 200
        clock.advance(timedelta(minutes=31))
        r = await c.get("/api/v1/auth/session")
        assert r.status_code == 401 and r.json()["error"]["code"] == "session_expired"
        # Absolute lifetime 12 h, even with continuous activity.
        await login(c, email)
        for _ in range(int(12 * 60 / 25)):
            clock.advance(timedelta(minutes=25))
            await c.get("/api/v1/auth/session")
        clock.advance(timedelta(minutes=25))
        assert (await c.get("/api/v1/auth/session")).status_code == 401

    run(settings, scenario)


def test_password_change_needs_reauth_revokes_other_sessions_and_rotates(
    settings: Settings, owner_engine: Engine
) -> None:
    email, _ = seed_user(owner_engine)

    async def scenario(make: Callable[..., httpx.AsyncClient], clock: FixedClock) -> None:
        c, other = make(), make()
        await login(c, email)
        await login(other, email)
        new_pw = "a much better passphrase"
        r = await c.post("/api/v1/auth/password", json={"new_password": new_pw}, headers=csrf(c))
        assert r.status_code == 403 and r.json()["error"]["code"] == "reauth_required"
        r = await c.post("/api/v1/auth/reauth", json={"password": "wrong password!!"}, headers=csrf(c))
        assert r.status_code == 403
        r = await c.post("/api/v1/auth/reauth", json={"password": GOOD}, headers=csrf(c))
        assert r.status_code == 204
        session = (await c.get("/api/v1/auth/session")).json()
        assert session["reauth_valid_until"] is not None
        r = await c.post("/api/v1/auth/password", json={"new_password": "password1234"}, headers=csrf(c))
        assert r.status_code == 422 and r.json()["error"]["details"] == [
            {"field": "password", "issue": "too_common"}
        ]
        r = await c.post("/api/v1/auth/password", json={"new_password": "short"}, headers=csrf(c))
        assert r.status_code == 422 and r.json()["error"]["details"][0]["issue"] == "too_short"
        before = c.cookies.get("__Host-iotn_session")
        r = await c.post("/api/v1/auth/password", json={"new_password": new_pw}, headers=csrf(c))
        assert r.status_code == 204
        assert c.cookies.get("__Host-iotn_session") != before
        assert (await c.get("/api/v1/auth/session")).status_code == 200
        assert (await other.get("/api/v1/auth/session")).status_code == 401  # other sessions revoked
        assert (await login(make(), email, GOOD)).status_code == 401
        assert (await login(make(), email, new_pw)).status_code == 200
        # The re-authentication window is 10 minutes.
        clock.advance(timedelta(minutes=11))
        r = await c.post(
            "/api/v1/auth/password", json={"new_password": "yet another passphrase"}, headers=csrf(c)
        )
        assert r.status_code == 403 and r.json()["error"]["code"] == "reauth_required"

    run(settings, scenario)


def test_throttle_progressive_lock_and_no_enumeration(settings: Settings, owner_engine: Engine) -> None:
    email, _ = seed_user(owner_engine)
    unknown = f"ghost-{uuid.uuid4().hex}@example.test"

    async def scenario(make: Callable[..., httpx.AsyncClient], clock: FixedClock) -> None:
        for n, target in enumerate((email, unknown)):  # same behaviour whether or not the account exists
            c = make(ip=f"2001:db8:1::{uuid.uuid4().hex[:4]}:{n}")
            codes = [(await login(c, target, "wrong password!!")).status_code for _ in range(6)]
            assert codes == [401] * 6  # attempts 1-5 free; the 6th is verified and starts a 2 s lock
            r = await login(c, target, GOOD)
            assert r.status_code == 429 and r.json()["error"]["code"] == "login_locked"
            assert 1 <= int(r.headers["retry-after"]) <= 3
            clock.advance(timedelta(seconds=3))
        assert (await login(make(), email, GOOD)).status_code == 200  # lock expired; success resets
        # Ten failures in the window give a 15-minute lock that even the right password cannot pass.
        for _ in range(10):
            await login(make(), email, "wrong password!!")
            clock.advance(timedelta(seconds=40))
        r = await login(make(), email, GOOD)
        assert r.status_code == 429 and int(r.headers["retry-after"]) > 600

    run(settings, scenario)


def test_shared_throttle_across_two_instances_is_race_safe(settings: Settings, owner_engine: Engine) -> None:
    """T-IAM-016: 50 parallel bad logins over two api instances never get more than 6 verifications."""
    email, _ = seed_user(owner_engine)

    async def scenario(make: Callable[..., httpx.AsyncClient], clock: FixedClock) -> None:
        a, b = make(0), make(1)
        results = await asyncio.gather(
            *(login(a if i % 2 else b, email, "wrong password!!") for i in range(50))
        )
        codes = [r.status_code for r in results]
        assert codes.count(401) <= 6 and codes.count(429) >= 44 and set(codes) <= {401, 429}
        # The lock set through both is enforced by each instance, even for the right password.
        assert (await login(make(0), email)).status_code == 429
        assert (await login(make(1), email)).status_code == 429

    run(settings, scenario, instances=2)


def test_throttle_store_unavailable_fails_closed(test_settings: Settings) -> None:
    dead = api_settings(test_settings, db_host="127.0.0.1", db_port=1, db_connect_timeout_s=1)

    async def scenario(make: Callable[..., httpx.AsyncClient], clock: FixedClock) -> None:
        r = await login(make(), "someone@example.test")
        assert r.status_code == 503 and r.json()["error"]["code"] == "dependency_unavailable"

    run(dead, scenario)


def test_auth_events_are_audited_without_secrets(
    settings: Settings, owner_engine: Engine, platform_engine: Engine
) -> None:
    email, uid = seed_user(owner_engine)

    async def scenario(make: Callable[..., httpx.AsyncClient], clock: FixedClock) -> None:
        c = make()
        await login(c, email, "wrong password!!")
        await login(c, email)
        await c.post("/api/v1/auth/logout", headers=csrf(c))

    with structlog.testing.capture_logs() as logs:
        run(settings, scenario)
    with platform_engine.connect() as c:  # org-less events are readable only through the platform pool
        rows = c.execute(
            text(
                "SELECT action, details::text FROM audit_events WHERE actor_id = :u ORDER BY occurred_at, id"
            ),
            {"u": uid},
        ).all()
    actions = [r.action for r in rows]
    assert actions == ["auth.login_failed", "auth.login_succeeded", "auth.logout"]
    assert all(GOOD not in r.details and "wrong password" not in r.details for r in rows)
    dumped = repr(logs)
    assert GOOD not in dumped and "wrong password" not in dumped and KEY_A not in dumped
