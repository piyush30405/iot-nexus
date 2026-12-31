"""Shared fixtures. Integration tests only ever touch the isolated iotn_test_* database (I-1)."""

import asyncio
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from pydantic import SecretStr
from sqlalchemy import Engine, create_engine

from iotnexus.config import Settings
from iotnexus.db.safety import require_test_database

REPO_ROOT = Path(__file__).resolve().parents[2]

if sys.platform == "win32":
    # psycopg async cannot use the Windows Proactor loop; containers (Linux) are unaffected.
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


def read_env_file(path: Path) -> dict[str, str]:
    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        key, sep, value = line.partition("=")
        if sep and not line.lstrip().startswith("#"):
            values[key.strip()] = value.strip()
    return values


@pytest.fixture(scope="session")
def test_settings() -> Settings:
    env_file = REPO_ROOT / ".env"
    if not env_file.exists():
        pytest.fail("integration tests need .env: run `uv run iotnexus dev init-secrets` and start Compose")
    env = read_env_file(env_file)
    settings = Settings(
        env="test",
        db_host="127.0.0.1",
        db_port=int(env.get("IOTN_HOST_PG_PORT", "15432")),
        db_name="iotn_test_main",
        db_app_password=SecretStr(env["IOTN_DB_APP_PASSWORD"]),
        db_owner_password=SecretStr(env["IOTN_DB_OWNER_PASSWORD"]),
    )
    require_test_database(settings)
    return settings


@pytest.fixture(scope="session")
def owner_engine(test_settings: Settings) -> Iterator[Engine]:
    engine = create_engine(test_settings.database_url("owner"))
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def app_engine(test_settings: Settings) -> Iterator[Engine]:
    engine = create_engine(test_settings.database_url("app"))
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def migrated(test_settings: Settings) -> None:
    from iotnexus.db import migrate

    migrate.upgrade(test_settings)


@pytest.fixture(scope="session")
def platform_engine(test_settings: Settings) -> Iterator[Engine]:
    """BYPASSRLS role, for asserting what the platform pool can and cannot read (P2-6, F-6)."""
    from iotnexus.ops.platform.db import PlatformDbSettings

    env = read_env_file(REPO_ROOT / ".env")
    cfg = PlatformDbSettings(
        db_host=test_settings.db_host,
        db_port=test_settings.db_port,
        db_name=test_settings.db_name,
        db_platform_password=SecretStr(env["IOTN_DB_PLATFORM_PASSWORD"]),
    )
    engine = create_engine(cfg.database_url())
    yield engine
    engine.dispose()
