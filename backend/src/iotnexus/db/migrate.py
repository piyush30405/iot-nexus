"""Alembic wrapper. Migrations always run as iotn_owner (ADR-0005)."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

from iotnexus.config import Settings

MIGRATIONS_DIR = Path(__file__).parent / "migrations"


def _config(settings: Settings | None = None) -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS_DIR))
    if settings is not None:
        # Passed as an attribute, not an ini option, so passwords are never ini-interpolated or printed.
        cfg.attributes["url"] = settings.database_url("owner")
    return cfg


def head_revision() -> str:
    head = ScriptDirectory.from_config(_config()).get_current_head()
    if head is None:
        raise RuntimeError("no migrations found")
    return head


def upgrade(settings: Settings, revision: str = "head") -> None:
    command.upgrade(_config(settings), revision)


def downgrade(settings: Settings, revision: str) -> None:
    command.downgrade(_config(settings), revision)
