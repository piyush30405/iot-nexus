"""Shared harness for API integration tests: app instances on their own engines, fixed clock, seeding.

Synthetic data only, in iotn_test_main (I-1). The keys below are fake and exist only for tests.
"""

import asyncio
import base64
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from pydantic import SecretStr
from sqlalchemy import Engine, text

from iotnexus.api.app import create_app
from iotnexus.clock import FixedClock
from iotnexus.config import Settings
from iotnexus.db.engine import create_engine_for
from iotnexus.identity import totp
from iotnexus.identity.crypto import SeedCipher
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


def run(
    settings: Settings, scenario: Scenario, *, instances: int = 1, mailer: Any = None, platform: bool = False
) -> None:
    """Run `scenario(make_client, clock)` against fresh app instances, each with its own engine and pool."""

    async def main() -> None:
        clock = FixedClock(T0)
        engines = [create_engine_for(settings, "app") for _ in range(instances)]
        factory = platform_factory(settings) if platform else None
        apps = [
            create_app(
                settings,
                "api",
                e,
                clock=clock,
                passwords=PASSWORDS,
                mailer=mailer,
                platform_engine_factory=factory,
            )
            for e in engines
        ]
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


# ---------- tenancy helpers (WP2.4+) ----------


class CapturingMailer:
    """Test double for the SMTP mailer: keeps messages in memory (bodies may hold one-time links)."""

    def __init__(self, fail: bool = False) -> None:
        self.sent: list[tuple[str, str, str, str]] = []
        self.fail = fail

    async def send(self, to: str, subject: str, body: str, *, template: str) -> bool:
        if self.fail:
            return False
        self.sent.append((to, subject, body, template))
        return True

    def token_in_last(self, marker: str = "#token=") -> str:
        body = self.sent[-1][2]
        return body.split(marker, 1)[1].split()[0]


@dataclass(frozen=True)
class Member:
    email: str
    user_id: uuid.UUID
    membership_id: uuid.UUID
    secret: bytes | None  # TOTP seed when enrolled


def create_org(owner_engine: Engine, name: str = "Org") -> uuid.UUID:
    org_id = uuid.uuid4()
    with owner_engine.begin() as c:
        c.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_id)})
        c.execute(
            text("INSERT INTO organizations (id, name, slug) VALUES (:i, :n, :s)"),
            {"i": org_id, "n": name, "s": f"o-{org_id.hex[:12]}"},
        )
    return org_id


def add_member(owner_engine: Engine, org_id: uuid.UUID, role: str, *, mfa: bool | None = None) -> Member:
    """New user with a membership. Admins get TOTP enrolled by default (seeded, encrypted with KEY_A)."""
    enrol = role == "org_admin" if mfa is None else mfa
    email = f"m-{uuid.uuid4().hex[:12]}@example.test"
    secret = totp.new_secret() if enrol else None
    with owner_engine.begin() as c:
        uid = c.execute(
            text(
                "INSERT INTO users (email, display_name, password_hash) "
                "VALUES (:e, 'Member', :h) RETURNING id"
            ),
            {"e": email, "h": PASSWORDS.hash(GOOD)},
        ).scalar_one()
        if secret is not None:
            c.execute(
                text(
                    "INSERT INTO user_mfa_totp (user_id, secret_enc, key_id, confirmed_at) "
                    "VALUES (:u, :s, 1, now())"
                ),
                {"u": uid, "s": SeedCipher(_key(KEY_A)).encrypt(uid, secret)},
            )
        c.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_id)})
        mid = c.execute(
            text("INSERT INTO memberships (organization_id, user_id, role) VALUES (:o, :u, :r) RETURNING id"),
            {"o": org_id, "u": uid, "r": role},
        ).scalar_one()
    return Member(email, uid, mid, secret)


def _key(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


async def sign_in(client: httpx.AsyncClient, member: Member, clock: FixedClock) -> None:
    """Password login, plus the TOTP step when enrolled (advancing the clock one step avoids replay)."""
    r = await login(client, member.email)
    assert r.status_code == 200, r.text
    if member.secret is not None:
        clock.advance(timedelta(seconds=30))
        code = totp.hotp(member.secret, totp.step_of(clock.now()))
        r = await client.post("/api/v1/auth/mfa/verify", json={"code": code}, headers=csrf(client))
        assert r.status_code == 200, r.text


def read_ports() -> tuple[int, int]:
    """Mailpit SMTP and API host ports from the local .env (LOCAL ONLY)."""
    from pathlib import Path

    env = {}
    for line in (Path(__file__).resolve().parents[3] / ".env").read_text(encoding="utf-8").splitlines():
        key, sep, value = line.partition("=")
        if sep and not line.startswith("#"):
            env[key.strip()] = value.strip()
    return int(env.get("IOTN_HOST_MAILPIT_SMTP_PORT", "11025")), int(
        env.get("IOTN_HOST_MAILPIT_UI_PORT", "18025")
    )


def platform_factory(settings: Settings) -> Callable[[], Any]:
    from sqlalchemy.ext.asyncio import create_async_engine

    from iotnexus.ops.platform.db import PlatformDbSettings

    password = read_env().get("IOTN_DB_PLATFORM_PASSWORD", "")
    cfg = PlatformDbSettings(
        db_host=settings.db_host,
        db_port=settings.db_port,
        db_name=settings.db_name,
        db_platform_password=SecretStr(password),
    )
    return lambda: create_async_engine(cfg.database_url())


def read_env() -> dict[str, str]:
    from pathlib import Path

    env = {}
    for line in (Path(__file__).resolve().parents[3] / ".env").read_text(encoding="utf-8").splitlines():
        key, sep, value = line.partition("=")
        if sep and not line.startswith("#"):
            env[key.strip()] = value.strip()
    return env


def add_platform_admin(owner_engine: Engine) -> Member:
    """Seeded exactly like the CLI would (is_platform_admin is writable only by iotn_owner)."""
    email = f"pa-{uuid.uuid4().hex[:12]}@example.test"
    secret = totp.new_secret()
    with owner_engine.begin() as c:
        uid = c.execute(
            text(
                "INSERT INTO users (email, display_name, password_hash, is_platform_admin) "
                "VALUES (:e, 'Platform', :h, true) RETURNING id"
            ),
            {"e": email, "h": PASSWORDS.hash(GOOD)},
        ).scalar_one()
        c.execute(
            text(
                "INSERT INTO user_mfa_totp (user_id, secret_enc, key_id, confirmed_at) "
                "VALUES (:u, :s, 1, now())"
            ),
            {"u": uid, "s": SeedCipher(_key(KEY_A)).encrypt(uid, secret)},
        )
    return Member(email, uid, uuid.uuid4(), secret)
