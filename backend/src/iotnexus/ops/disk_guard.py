"""Disk guard for local measurement and scaled tests (C-12.7, interpretation I-2, T-OPS-008).

The floors and caps are constants on purpose: callers may tighten them, never loosen them.
"""

import shutil
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

GIB = 1024**3
FREE_FLOOR_BYTES = 40 * GIB  # mandatory floor while running (I-2)
START_FLOOR_BYTES = 50 * GIB  # refuse to start below this
MAX_DATA_BYTES = 5 * GIB  # strict data cap (I-2)
MAX_DURATION_S = 15 * 60  # strict duration cap (I-2)


class _Usage(Protocol):
    @property
    def free(self) -> int: ...


class DiskGuardViolation(RuntimeError):
    pass


@dataclass
class DiskGuard:
    path: Path
    data_budget_bytes: int = MAX_DATA_BYTES
    max_duration_s: float = MAX_DURATION_S
    disk_usage: Callable[[Path], _Usage] = shutil.disk_usage
    clock: Callable[[], float] = time.monotonic
    _started_at: float | None = field(default=None, init=False)

    def __post_init__(self) -> None:
        if not 0 < self.data_budget_bytes <= MAX_DATA_BYTES:
            raise ValueError(f"data budget must be in (0, {MAX_DATA_BYTES}] bytes")
        if not 0 < self.max_duration_s <= MAX_DURATION_S:
            raise ValueError(f"duration must be in (0, {MAX_DURATION_S}] seconds")

    def free_bytes(self) -> int:
        return self.disk_usage(self.path).free

    def start(self) -> None:
        free = self.free_bytes()
        if free < START_FLOOR_BYTES:
            raise DiskGuardViolation(f"free disk {free / GIB:.1f} GiB is below the start floor of 50 GiB")
        self._started_at = self.clock()

    def check(self, data_bytes_used: int) -> None:
        if self._started_at is None:
            raise DiskGuardViolation("guard not started")
        free = self.free_bytes()
        if free < FREE_FLOOR_BYTES:
            raise DiskGuardViolation(f"free disk {free / GIB:.1f} GiB fell below the mandatory 40 GiB floor")
        if data_bytes_used > self.data_budget_bytes:
            raise DiskGuardViolation(f"data {data_bytes_used / GIB:.2f} GiB exceeds the budget")
        if self.clock() - self._started_at > self.max_duration_s:
            raise DiskGuardViolation("maximum duration exceeded")
