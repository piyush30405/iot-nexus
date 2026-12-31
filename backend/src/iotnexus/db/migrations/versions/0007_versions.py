"""Optimistic locking for organisations and memberships (API_SPEC §1 "Concurrency", DATA_MODEL §1).

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-31
"""

from alembic import op

from iotnexus.db.migration_helpers import APP, PLATFORM, grant

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table in ("organizations", "memberships"):
        op.execute(f"ALTER TABLE {table} ADD COLUMN version integer NOT NULL DEFAULT 1 CHECK (version >= 1)")
        grant(table, APP, "UPDATE (version)")
    grant("organizations", PLATFORM, "UPDATE (version)")


def downgrade() -> None:
    for table in ("memberships", "organizations"):
        op.execute(f"ALTER TABLE {table} DROP COLUMN version")
