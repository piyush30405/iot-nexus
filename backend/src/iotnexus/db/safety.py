"""Test-data isolation guard (interpretation I-1): destructive test tooling only touches isolated test DBs."""

from iotnexus.config import Settings

TEST_DB_PREFIX = "iotn_test_"


class UnsafeDatabaseTarget(RuntimeError):
    pass


def require_test_database(settings: Settings) -> None:
    if settings.env != "test" or not settings.db_name.startswith(TEST_DB_PREFIX):
        raise UnsafeDatabaseTarget(
            f"refusing to run: needs IOTN_ENV=test and a database named {TEST_DB_PREFIX}* "
            f"(got env={settings.env!r}, db={settings.db_name!r})"
        )
