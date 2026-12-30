"""T-OPS-008 disk guard, I-1 test-database guard, local secret generation, config errors."""

from collections import namedtuple
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr

from iotnexus.config import ConfigError, Settings
from iotnexus.db.safety import UnsafeDatabaseTarget, require_test_database
from iotnexus.dev.secrets import PLACEHOLDER, init_secrets
from iotnexus.ops.disk_guard import GIB, DiskGuard, DiskGuardViolation

Usage = namedtuple("Usage", "total used free")


def guard(free_gib: float, clock: list[float] | None = None, **kw: Any) -> DiskGuard:
    t = clock or [0.0]
    return DiskGuard(
        Path("."), disk_usage=lambda _p: Usage(0, 0, int(free_gib * GIB)), clock=lambda: t[0], **kw
    )


class TestDiskGuard:
    def test_refuses_to_start_below_50_gib(self) -> None:
        with pytest.raises(DiskGuardViolation, match="start floor"):
            guard(49.9).start()

    def test_aborts_below_mandatory_40_gib_floor(self) -> None:
        free = [60.0]
        g = DiskGuard(Path("."), disk_usage=lambda _p: Usage(0, 0, int(free[0] * GIB)))
        g.start()
        g.check(0)
        free[0] = 39.9
        with pytest.raises(DiskGuardViolation, match="40 GiB floor"):
            g.check(0)

    def test_aborts_over_data_budget(self) -> None:
        g = guard(80, data_budget_bytes=GIB)
        g.start()
        g.check(GIB)
        with pytest.raises(DiskGuardViolation, match="exceeds the budget"):
            g.check(GIB + 1)

    def test_aborts_after_max_duration(self) -> None:
        clock = [0.0]
        g = guard(80, clock=clock)
        g.start()
        clock[0] = 15 * 60
        g.check(0)
        clock[0] = 15 * 60 + 1
        with pytest.raises(DiskGuardViolation, match="duration"):
            g.check(0)

    @pytest.mark.parametrize("kwargs", [{"data_budget_bytes": 5 * GIB + 1}, {"max_duration_s": 15 * 60 + 1}])
    def test_caps_cannot_be_loosened(self, kwargs: dict[str, Any]) -> None:
        with pytest.raises(ValueError):
            guard(80, **kwargs)

    def test_check_requires_start(self) -> None:
        with pytest.raises(DiskGuardViolation, match="not started"):
            guard(80).check(0)


@pytest.mark.parametrize(
    ("env", "db", "ok"),
    [("test", "iotn_test_main", True), ("local", "iotn_test_main", False), ("test", "iotnexus", False)],
)
def test_require_test_database(env: Any, db: str, ok: bool) -> None:
    settings = Settings(env=env, db_name=db)
    if ok:
        require_test_database(settings)
    else:
        with pytest.raises(UnsafeDatabaseTarget):
            require_test_database(settings)


def test_init_secrets_generates_unique_values_and_never_overwrites(tmp_path: Path) -> None:
    example = tmp_path / ".env.example"
    example.write_text(
        f"# comment {PLACEHOLDER}\nA={PLACEHOLDER}\nB={PLACEHOLDER}\nPORT=1\n", encoding="utf-8"
    )
    target = tmp_path / ".env"
    assert init_secrets(example, target) == 2
    lines = [line for line in target.read_text(encoding="utf-8").splitlines() if not line.startswith("#")]
    values = dict(line.split("=", 1) for line in lines)
    assert values["PORT"] == "1"
    assert values["A"] != values["B"]
    assert all(len(values[k]) >= 40 and PLACEHOLDER not in values[k] for k in ("A", "B"))
    with pytest.raises(FileExistsError):
        init_secrets(example, target)


def test_missing_password_error_does_not_leak_other_values() -> None:
    settings = Settings(db_owner_password=SecretStr("owner-secret"))
    with pytest.raises(ConfigError) as exc:
        settings.database_url("app")
    assert "owner-secret" not in str(exc.value)
    assert "owner-secret" not in repr(settings)
