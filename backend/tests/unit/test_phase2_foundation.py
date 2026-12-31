"""WP2.0: configuration keys and production guards, init-secrets merging, Clock, error mapping, and the
static lints that protect tenant context (T-IAM-013 lint part) and platform confinement (P2-6)."""

import base64
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr

from iotnexus.api.errors import install_error_handlers
from iotnexus.clock import FixedClock
from iotnexus.config import ConfigError, Settings
from iotnexus.dev.secrets import PLACEHOLDER, add_missing_secrets
from iotnexus.errors import LoginLocked, NotFound

SRC = Path(__file__).resolve().parents[2] / "src" / "iotnexus"


def key(seed: int) -> SecretStr:
    return SecretStr(
        base64.urlsafe_b64encode(bytes((seed + i * 7) % 256 for i in range(32))).decode().rstrip("=")
    )


def settings(**kw: object) -> Settings:
    base: dict[str, object] = {"data_key": key(1), "session_key": key(2)}
    base.update(kw)
    return Settings(**base)  # type: ignore[arg-type]


def test_keys_decode_to_256_bits_and_valid_config_passes() -> None:
    s = settings()
    assert len(s.data_key_bytes()) == 32
    s.validate_for_api()


@pytest.mark.parametrize(
    ("value", "fragment"),
    [("", "not set"), ("!!!not-base64!!!", "base64url"), ("c2hvcnQ", "32 bytes"), ("A" * 43, "too weak")],
)
def test_bad_keys_fail_closed_without_echoing_the_value(value: str, fragment: str) -> None:
    s = settings(data_key=SecretStr(value))
    with pytest.raises(ConfigError) as exc:
        s.validate_for_api()
    assert fragment in str(exc.value)
    if value:
        assert value not in str(exc.value)
    assert value not in repr(s) or not value


def test_identical_keys_are_refused() -> None:
    with pytest.raises(ConfigError, match="must differ"):
        settings(session_key=key(1)).validate_for_api()


def test_prod_refuses_disabled_admin_mfa_and_plain_http_origin() -> None:
    with pytest.raises(ConfigError, match="IOTN_REQUIRE_ADMIN_MFA"):
        settings(env="prod", require_admin_mfa=False, public_origin="https://app.example").validate_for_api()
    with pytest.raises(ConfigError, match="https"):
        settings(env="prod").validate_for_api()
    settings(env="prod", public_origin="https://app.example").validate_for_api()


def test_trusted_proxies_parse_from_csv_and_reject_garbage(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("IOTN_TRUSTED_PROXY_CIDRS", "10.0.0.0/8, 192.168.1.1/32")
    assert Settings().trusted_proxy_cidrs == ["10.0.0.0/8", "192.168.1.1/32"]
    monkeypatch.setenv("IOTN_TRUSTED_PROXY_CIDRS", "not-a-network")
    with pytest.raises(ValueError, match="invalid network"):
        Settings()
    monkeypatch.delenv("IOTN_TRUSTED_PROXY_CIDRS")
    assert Settings().trusted_proxy_cidrs == []


def test_platform_password_is_not_part_of_general_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("IOTN_DB_PLATFORM_PASSWORD", "platform-secret-value")
    s = Settings()
    assert not any("platform" in name for name in type(s).model_fields)
    assert "platform-secret-value" not in repr(s) and "platform-secret-value" not in str(s.model_dump())


def test_add_missing_secrets_appends_only_new_keys(tmp_path: Path) -> None:
    example = tmp_path / ".env.example"
    example.write_text(f"# c\nA={PLACEHOLDER}\nNEW_KEY={PLACEHOLDER}\nPLAIN=x\n", encoding="utf-8")
    target = tmp_path / ".env"
    target.write_text("A=keep-me\nLOCAL_ONLY=1\n", encoding="utf-8")
    assert add_missing_secrets(example, target) == ["NEW_KEY", "PLAIN"]
    values = dict(line.split("=", 1) for line in target.read_text(encoding="utf-8").splitlines())
    assert values["A"] == "keep-me" and values["LOCAL_ONLY"] == "1" and values["PLAIN"] == "x"
    assert len(values["NEW_KEY"]) >= 40 and PLACEHOLDER not in values["NEW_KEY"]
    assert add_missing_secrets(example, target) == []


def test_fixed_clock_requires_aware_time_and_advances() -> None:
    with pytest.raises(ValueError):
        FixedClock(datetime(2026, 1, 1))
    clock = FixedClock(datetime(2026, 1, 1, tzinfo=UTC))
    clock.advance(timedelta(minutes=31))
    assert clock.now() == datetime(2026, 1, 1, 0, 31, tzinfo=UTC)


def test_domain_errors_map_to_the_envelope_with_retry_after() -> None:
    app = FastAPI()
    install_error_handlers(app)

    @app.get("/nf")
    def nf() -> None:
        raise NotFound()

    @app.get("/locked")
    def locked() -> None:
        raise LoginLocked(retry_after_s=900)

    client = TestClient(app)
    r = client.get("/nf")
    assert r.status_code == 404 and r.json()["error"]["code"] == "resource_not_found"
    r = client.get("/locked")
    assert r.status_code == 429 and r.headers["Retry-After"] == "900"
    assert r.json()["error"]["code"] == "login_locked"


SESSION_SET = re.compile(
    r"\bSET\s+(SESSION\s+)?app\.|set_config\(\s*'app\.[a-z_]+'\s*,[^)]*,\s*false\s*\)", re.I
)


def test_no_session_level_tenant_setting_anywhere_in_source() -> None:
    offenders = [
        str(p.relative_to(SRC))
        for p in SRC.rglob("*.py")
        if SESSION_SET.search(p.read_text(encoding="utf-8"))
    ]
    assert offenders == []


def test_bundled_password_denylist_loads_with_recorded_provenance() -> None:
    from iotnexus.identity.passwords import MIN_LENGTH, load_denylist

    path = SRC / "identity" / "data" / "common_passwords.txt"
    entries = load_denylist(path)
    assert len(entries) >= 1000 and "1qaz2wsx3edc" in entries
    assert all(len(e) >= MIN_LENGTH for e in entries)  # shorter ones fail the length rule anyway
    header = path.read_text(encoding="utf-8")
    assert "SecLists" in header and "MIT" in header
    assert "c2e5696882c603b76bb67a47ee970897e5a76fc4c3f5547abe3d0ca340c576e0" in header
