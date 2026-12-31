"""Shared, race-safe authentication throttle in PostgreSQL (ADR-0015 C-15.1, FR-IAM-009, TH-01).

One atomic `INSERT … ON CONFLICT … RETURNING` per attempt, in its own transaction, *before* any password,
TOTP or token verification. Concurrent attempts from any number of api instances serialise on the row lock,
so a parallel burst cannot exceed the limit. An attempt is allowed only if the key was not already locked.

Policy per key, sliding 15-minute window: attempts 1-5 are free; attempts 6-9 each start a short lock of
2, 4, 8 and 16 s (progressive delay); the 10th starts a 15-minute lock (ADR-0006). Attempts are counted
before verification (race safety). A success then resets the account key (`email:`, `mfa:`, `reauth:`)
and refunds one attempt on the `ip:` key, so only failures accumulate per IP (a shared office IP is not
locked by good logins).

Keys are HMAC digests, so the table never holds raw e-mail or IP addresses. If the store is unavailable,
callers get DependencyUnavailable (503) and verification does not run (fail closed).
"""

import hashlib
import hmac
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine

from iotnexus.errors import DependencyUnavailable, LoginLocked

WINDOW = timedelta(minutes=15)
FREE_ATTEMPTS = 5
HARD_LOCK_AFTER = 10
HARD_LOCK = timedelta(minutes=15)

_ATTEMPT = text(
    """
    INSERT INTO auth_throttle AS t (key, window_start, failures, locked_until)
    VALUES (:key, :now, 1, NULL)
    ON CONFLICT (key) DO UPDATE SET
        window_start = CASE
            WHEN t.locked_until > :now THEN t.window_start
            WHEN t.window_start <= :now - CAST(:window AS interval) THEN :now
            ELSE t.window_start END,
        failures = CASE
            WHEN t.locked_until > :now THEN t.failures
            WHEN t.window_start <= :now - CAST(:window AS interval) THEN 1
            ELSE t.failures + 1 END,
        locked_until = CASE
            WHEN t.locked_until > :now THEN t.locked_until
            WHEN t.window_start <= :now - CAST(:window AS interval) THEN NULL
            WHEN t.failures + 1 >= :hard_after THEN :now + CAST(:hard_lock AS interval)
            WHEN t.failures + 1 > :free THEN
                :now + make_interval(secs => power(2, t.failures + 1 - :free)::int)
            ELSE NULL END
    RETURNING old.locked_until AS was_locked_until, new.locked_until AS locked_until, new.failures AS failures
    """
)
_RESET = text("DELETE FROM auth_throttle WHERE key = :key")
# A success refunds the attempt it was counted for. If that brings the key back within the free
# allowance, any short lock the attempt itself started is lifted too. A key that is still over the allowance
# keeps its lock, so offsetting failures with own successes never unlocks a hard-locked key.
_REFUND = text(
    "UPDATE auth_throttle SET failures = greatest(failures - 1, 0), "
    "locked_until = CASE WHEN failures - 1 <= :free THEN NULL ELSE locked_until END "
    "WHERE key = :key"
)


@dataclass(frozen=True)
class Attempt:
    allowed: bool
    failures: int
    retry_after_s: int


class Throttle:
    def __init__(self, engine: AsyncEngine, key_secret: bytes) -> None:
        self._engine = engine
        self._secret = key_secret

    def key(self, kind: str, value: str) -> str:
        mac = hmac.new(self._secret, f"{kind}:{value}".encode(), hashlib.sha256).hexdigest()[:40]
        return f"{kind}:{mac}"

    async def attempt(self, keys: list[str], now: datetime) -> None:
        """Count one attempt on every key; raise LoginLocked if any key was already locked."""
        retry = 0
        try:
            async with self._engine.begin() as conn:
                for key in sorted(keys):  # fixed order: no deadlocks between concurrent multi-key attempts
                    row = (
                        await conn.execute(
                            _ATTEMPT,
                            {
                                "key": key,
                                "now": now,
                                "window": f"{int(WINDOW.total_seconds())} seconds",
                                "hard_lock": f"{int(HARD_LOCK.total_seconds())} seconds",
                                "hard_after": HARD_LOCK_AFTER,
                                "free": FREE_ATTEMPTS,
                            },
                        )
                    ).one()
                    if row.was_locked_until is not None and row.was_locked_until > now:
                        retry = max(retry, int((row.was_locked_until - now).total_seconds()) + 1)
        except SQLAlchemyError:
            raise DependencyUnavailable() from None
        if retry:
            raise LoginLocked(retry_after_s=retry)

    async def reset(self, key: str) -> None:
        try:
            async with self._engine.begin() as conn:
                await conn.execute(_RESET, {"key": key})
        except SQLAlchemyError:
            raise DependencyUnavailable() from None

    async def succeeded(self, ip: str | None, now: datetime, *, reset: str | None = None) -> None:
        """After a successful verification: reset the account key and refund the IP attempt, so only
        failures accumulate per IP (many admins behind one NAT are never locked by good attempts)."""
        if reset:
            await self.reset(reset)
        if ip:
            await self.refund(self.key("ip", ip), now)

    async def refund(self, key: str, now: datetime) -> None:
        try:
            async with self._engine.begin() as conn:
                await conn.execute(_REFUND, {"key": key, "free": FREE_ATTEMPTS})
        except SQLAlchemyError:
            raise DependencyUnavailable() from None
