"""Platform administration support (AUTHZ_MODEL §3, D-30).

- `password_reset_tokens`: one-time reset links issued only by the platform CLI (D-30). SHA-256 at rest,
  single use, at most 1 h. Global credential table: no platform-role access (F-6).
- The platform role may INSERT audit events (append-only like the app role: no UPDATE/DELETE), so platform
  actions are audited in the same transaction as the change.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-31
"""

from alembic import op

from iotnexus.db.migration_helpers import APP, PLATFORM, grant, reset

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE password_reset_tokens (
            id uuid PRIMARY KEY DEFAULT uuidv7(),
            user_id uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
            token_hash bytea NOT NULL UNIQUE CHECK (length(token_hash) = 32),
            created_at timestamptz NOT NULL DEFAULT now(),
            expires_at timestamptz NOT NULL,
            used_at timestamptz,
            CHECK (expires_at > created_at AND expires_at <= created_at + interval '1 hour')
        )
        """
    )
    op.execute("CREATE INDEX password_reset_tokens_user_idx ON password_reset_tokens (user_id)")
    reset("password_reset_tokens")
    grant("password_reset_tokens", APP, "SELECT", "UPDATE (used_at)")
    grant("audit_events", PLATFORM, "INSERT")


def downgrade() -> None:
    op.execute("REVOKE INSERT ON audit_events FROM iotn_platform")
    op.execute("DROP TABLE password_reset_tokens")
