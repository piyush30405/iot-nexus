"""Shared harness for API integration tests: app instances on their own engines, fixed clock, seeding.

Synthetic data only, in iotn_test_main (I-1). The keys below are fake and exist only for tests.
"""

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

import httpx
from pydantic import SecretStr
from sqlalchemy import Engine, text

from iotnexus.api.app import create_app
from iotnexus.clock import FixedClock
from iotnexus.config import Settings
from iotnexus.db.engine import create_engine_for
from iotnexus.identity.passwords import Passwords, make_hasher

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


APPS: list[Any] = []  # the running apps of the current scenario (for service-level setup in tests)

Scenario = Callable[[Callable[..., httpx.AsyncClient], FixedClock], Awaitable[None]]


def run(settings: Settings, scenario: Scenario, *, instances: int = 1) -> None:
    """Run `scenario(make_client, clock)` against fresh app instances, each with its own engine and pool."""

    async def main() -> None:
        clock = FixedClock(T0)
        engines = [create_engine_for(settings, "app") for _ in range(instances)]
        apps = [create_app(settings, "api", e, clock=clock, passwords=PASSWORDS) for e in engines]
        APPS[:] = apps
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
