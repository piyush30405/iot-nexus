"""BYPASSRLS database access for platform operations only (ADR-0005, P2-6).

Import-linter forbids every other module from importing this one, so ordinary request handlers
never hold the platform credentials or engine. Every use is audited by the platform service.
"""

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from iotnexus.config import ConfigError, db_url


class PlatformDbSettings(BaseSettings):
    """BYPASSRLS credentials. Read only by `iotnexus.ops.platform` (import-linter contract, P2-6)."""

    model_config = SettingsConfigDict(env_prefix="IOTN_", extra="ignore")

    db_host: str = "postgres"
    db_port: int = 5432
    db_name: str = "iotnexus"
    db_platform_password: SecretStr = SecretStr("")
    db_connect_timeout_s: int = 3

    def database_url(self) -> URL:
        if not self.db_platform_password.get_secret_value():
            raise ConfigError("IOTN_DB_PLATFORM_PASSWORD is not set")
        return db_url(
            "iotn_platform",
            self.db_platform_password,
            self.db_host,
            self.db_port,
            self.db_name,
            self.db_connect_timeout_s,
        )


def create_platform_engine(settings: PlatformDbSettings | None = None) -> AsyncEngine:
    cfg = settings or PlatformDbSettings()
    return create_async_engine(
        cfg.database_url(), pool_pre_ping=True, pool_size=2, max_overflow=0, pool_reset_on_return="rollback"
    )
