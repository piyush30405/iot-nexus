"""Process configuration from IOTN_* environment variables (DEPLOYMENT_STRATEGY §3).

Secret values are `SecretStr` and never appear in messages, logs or reprs (P2-9).
The platform (BYPASSRLS) database password is deliberately *not* part of `Settings`: only
`iotnexus.ops.platform.db` reads it (P2-6, ADR-0005).
"""

import base64
import binascii
import ipaddress
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy.engine import URL

Env = Literal["local", "test", "prod"]
DbRole = Literal["app", "owner"]
KEY_BYTES = 32


class ConfigError(RuntimeError):
    """Configuration is missing or invalid. Messages never include secret values."""


def decode_key(value: SecretStr, name: str) -> bytes:
    """Decode a base64url 256-bit key (as written by `iotnexus dev init-secrets`)."""
    raw = value.get_secret_value()
    if not raw:
        raise ConfigError(f"{name} is not set")
    try:
        key = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
    except (binascii.Error, ValueError):
        raise ConfigError(f"{name} is not valid base64url") from None
    if len(key) != KEY_BYTES:
        raise ConfigError(f"{name} must decode to {KEY_BYTES} bytes")
    if len(set(key)) < 8:
        raise ConfigError(f"{name} is too weak (low entropy)")
    return key


def db_url(user: str, password: SecretStr, host: str, port: int, name: str, timeout_s: int) -> URL:
    return URL.create(
        "postgresql+psycopg",
        username=user,
        password=password.get_secret_value(),
        host=host,
        port=port,
        database=name,
        query={"connect_timeout": str(timeout_s)},
    )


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

    # Phase 2: identity and admin MFA (ADR-0006, PHASE_2_PLAN §3).
    data_key: SecretStr = SecretStr("")  # AES-256-GCM for TOTP seeds; HMAC key for recovery codes
    session_key: SecretStr = SecretStr("")  # HMAC key binding CSRF tokens to sessions
    require_admin_mfa: bool = True  # C-6.1; prod refuses to start with False
    trusted_proxy_cidrs: Annotated[list[str], NoDecode] = Field(default_factory=list)
    public_origin: str = "http://127.0.0.1:15173"  # SPA origin: Origin allowlist (TH-03) and e-mail links
    smtp_host: str = "mailpit"
    smtp_port: int = 1025
    smtp_timeout_s: float = 5.0  # A-1
    mail_from: str = "IoT Nexus <no-reply@iotnexus.local>"

    @field_validator("trusted_proxy_cidrs", mode="before")
    @classmethod
    def _split_cidrs(cls, value: object) -> object:
        if isinstance(value, str):
            return [v.strip() for v in value.split(",") if v.strip()]
        return value

    @field_validator("trusted_proxy_cidrs")
    @classmethod
    def _valid_cidrs(cls, value: list[str]) -> list[str]:
        for cidr in value:
            try:
                ipaddress.ip_network(cidr, strict=False)
            except ValueError:
                raise ValueError("IOTN_TRUSTED_PROXY_CIDRS contains an invalid network") from None
        return value

    def database_url(self, role: DbRole) -> URL:
        password = self.db_app_password if role == "app" else self.db_owner_password
        if not password.get_secret_value():
            raise ConfigError(f"IOTN_DB_{role.upper()}_PASSWORD is not set")
        return db_url(
            f"iotn_{role}", password, self.db_host, self.db_port, self.db_name, self.db_connect_timeout_s
        )

    def data_key_bytes(self) -> bytes:
        return decode_key(self.data_key, "IOTN_DATA_KEY")

    def session_key_bytes(self) -> bytes:
        return decode_key(self.session_key, "IOTN_SESSION_KEY")

    def validate_for_api(self) -> None:
        """Startup checks for the api role. Fails closed (C-6.1 production check, P2-9)."""
        data_key = self.data_key_bytes()
        session_key = self.session_key_bytes()
        if data_key == session_key:
            raise ConfigError("IOTN_DATA_KEY and IOTN_SESSION_KEY must differ")
        if self.env == "prod":
            if not self.require_admin_mfa:
                raise ConfigError("IOTN_REQUIRE_ADMIN_MFA must be true when IOTN_ENV=prod (C-6.1)")
            if not self.public_origin.startswith("https://"):
                raise ConfigError("IOTN_PUBLIC_ORIGIN must be https when IOTN_ENV=prod")
