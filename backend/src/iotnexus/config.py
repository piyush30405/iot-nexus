"""Process configuration from IOTN_* environment variables (DEPLOYMENT_STRATEGY §3)."""

from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL

Env = Literal["local", "test", "prod"]
DbRole = Literal["app", "owner"]


class ConfigError(RuntimeError):
    """Configuration is missing or invalid. Messages never include secret values."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="IOTN_", extra="ignore")

    env: Env = "local"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    db_host: str = "postgres"
    db_port: int = 5432
    db_name: str = "iotnexus"
    db_app_password: SecretStr = SecretStr("")
    db_owner_password: SecretStr = SecretStr("")
    db_connect_timeout_s: int = 3
    http_port: int = 8000
    metrics_port: int = 9100

    def database_url(self, role: DbRole) -> URL:
        password = self.db_app_password if role == "app" else self.db_owner_password
        if not password.get_secret_value():
            raise ConfigError(f"IOTN_DB_{role.upper()}_PASSWORD is not set")
        return URL.create(
            "postgresql+psycopg",
            username=f"iotn_{role}",
            password=password.get_secret_value(),
            host=self.db_host,
            port=self.db_port,
            database=self.db_name,
            query={"connect_timeout": str(self.db_connect_timeout_s)},
        )
