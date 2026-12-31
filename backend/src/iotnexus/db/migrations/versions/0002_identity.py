"""Identity: users, sessions and the shared authentication throttle (ADR-0006, ADR-0015, PHASE_2_PLAN §5.2).

Global tables (no organization_id, no RLS), reachable only through the identity module. The platform role
gets no access to credential tables and only non-secret user columns (F-6). `is_platform_admin` cannot be
set or changed by the app role (AUTHZ_MODEL §3): only the CLI, which runs as iotn_owner, can do that.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-31
"""

from alembic import op

from iotnexus.db.migration_helpers import APP, PLATFORM, grant, reset

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE users (
            id uuid PRIMARY KEY DEFAULT uuidv7(),
            email citext NOT NULL UNIQUE
                CHECK (length(email) <= 254 AND email ~ '^[^@\\s]+@[^@\\s]+$'),
            display_name text NOT NULL CHECK (length(display_name) BETWEEN 1 AND 100),
            password_hash text NOT NULL CHECK (password_hash LIKE '$argon2id$%'),
            is_platform_admin boolean NOT NULL DEFAULT false,
            status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'deactivated')),
            password_changed_at timestamptz NOT NULL DEFAULT now(),
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    reset("users")
    grant("users", APP, "SELECT", "INSERT (email, display_name, password_hash)")
    grant("users", APP, "UPDATE (display_name, password_hash, password_changed_at, updated_at)")
    grant("users", PLATFORM, "SELECT (id, email, display_name, status, is_platform_admin, created_at)")

    op.execute(
        """
        CREATE TABLE user_sessions (
            id uuid PRIMARY KEY DEFAULT uuidv7(),
            user_id uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
            token_hash bytea NOT NULL UNIQUE CHECK (length(token_hash) = 32),
            created_at timestamptz NOT NULL DEFAULT now(),
            last_seen_at timestamptz NOT NULL DEFAULT now(),
            idle_expires_at timestamptz NOT NULL,
            absolute_expires_at timestamptz NOT NULL,
            mfa_verified_at timestamptz,
            reauth_at timestamptz,
            ip inet,
            user_agent text CHECK (length(user_agent) <= 256),
            CHECK (idle_expires_at <= absolute_expires_at)
        )
        """
    )
    op.execute("CREATE INDEX user_sessions_user_idx ON user_sessions (user_id)")
    op.execute("CREATE INDEX user_sessions_expiry_idx ON user_sessions (absolute_expires_at)")
    reset("user_sessions")
    grant("user_sessions", APP, "SELECT", "INSERT", "DELETE")
    grant("user_sessions", APP, "UPDATE (last_seen_at, idle_expires_at, mfa_verified_at, reauth_at)")

    op.execute(
        """
        CREATE TABLE auth_throttle (
            key text PRIMARY KEY CHECK (length(key) BETWEEN 3 AND 300),
            window_start timestamptz NOT NULL,
            failures integer NOT NULL CHECK (failures >= 0),
            locked_until timestamptz
        )
        """
    )
    op.execute("CREATE INDEX auth_throttle_window_idx ON auth_throttle (window_start)")
    reset("auth_throttle")
    grant("auth_throttle", APP, "SELECT", "INSERT", "UPDATE", "DELETE")


def downgrade() -> None:
    op.execute("DROP TABLE auth_throttle")
    op.execute("DROP TABLE user_sessions")
    op.execute("DROP TABLE users")
