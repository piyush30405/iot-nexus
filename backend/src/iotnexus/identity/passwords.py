"""Password hashing and policy (ADR-0006, NFR-SEC-003, P2-8).

Argon2id with the OWASP parameters m = 19 MiB, t = 2, p = 1 (hash 32 bytes, salt 16 bytes); hashes are
upgraded on login when the parameters change. Cheaper parameters exist only for IOTN_ENV=test so the
suite stays fast; they are refused in every other environment.

Policy (NIST 800-63B): 12-256 characters, not on the bundled common-password list, not the e-mail
address. No composition rules.
"""

import unicodedata
from pathlib import Path

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from iotnexus.config import Env
from iotnexus.errors import ValidationFailed

MIN_LENGTH, MAX_LENGTH = 12, 256
# Argon2id parameters: (time_cost, memory_cost in KiB, parallelism, hash_len, salt_len).
PRODUCTION_PARAMS: tuple[int, int, int, int, int] = (2, 19 * 1024, 1, 32, 16)
TEST_PARAMS: tuple[int, int, int, int, int] = (1, 1024, 1, 32, 16)


def make_hasher(env: Env, *, fast_for_tests: bool = False) -> PasswordHasher:
    if fast_for_tests and env != "test":
        raise RuntimeError("fast Argon2 parameters are allowed only with IOTN_ENV=test")
    t, m, p, hash_len, salt_len = TEST_PARAMS if fast_for_tests else PRODUCTION_PARAMS
    return PasswordHasher(
        time_cost=t, memory_cost=m, parallelism=p, hash_len=hash_len, salt_len=salt_len, type=Type.ID
    )


class Passwords:
    def __init__(self, hasher: PasswordHasher, denylist: frozenset[str]) -> None:
        self._hasher = hasher
        self._denylist = denylist
        # Verified against for unknown accounts so timing does not reveal whether an e-mail exists.
        self._dummy = hasher.hash("dummy-password-for-timing-equalisation")

    @staticmethod
    def normalise(password: str) -> str:
        return unicodedata.normalize("NFKC", password)

    def hash(self, password: str) -> str:
        return self._hasher.hash(self.normalise(password))

    def verify(self, stored_hash: str, password: str) -> bool:
        try:
            return self._hasher.verify(stored_hash, self.normalise(password))
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False

    def verify_dummy(self, password: str) -> None:
        self.verify(self._dummy, password)

    def needs_rehash(self, stored_hash: str) -> bool:
        try:
            return self._hasher.check_needs_rehash(stored_hash)
        except InvalidHashError:
            return True

    def check_policy(self, password: str, email: str) -> None:
        pw = self.normalise(password)
        issue = None
        if len(pw) < MIN_LENGTH:
            issue = "too_short"
        elif len(pw) > MAX_LENGTH:
            issue = "too_long"
        elif pw.casefold() in self._denylist or pw.casefold() == email.casefold():
            issue = "too_common"
        if issue:
            raise ValidationFailed(
                "The password does not meet the password policy.", details=[("password", issue)]
            )


def load_denylist(path: Path) -> frozenset[str]:
    """One password per line, compared case-insensitively. A missing or empty list fails closed."""
    entries = frozenset(
        unicodedata.normalize("NFKC", line.strip()).casefold()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    )
    if not entries:
        raise RuntimeError(f"password denylist {path.name} is empty")
    return entries
