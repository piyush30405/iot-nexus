"""Admin MFA storage (ADR-0006 C-6.1, D-29, P2-1..P2-3, P2-9, P2-10).

- `user_mfa_totp`: the TOTP seed only as AES-256-GCM ciphertext (key id + nonce + ciphertext; AAD = user id).
  `last_used_step` gives replay protection (P2-3). `confirmed_at` is NULL until enrolment is confirmed.
- `user_recovery_codes`: HMAC-SHA-256 of each code, single use (`used_at`), never the code itself (P2-10).
- `mfa_enrollment_tokens`: single-use, short-lived, bound to one user (P2-2); only the SHA-256 is stored.
No platform access to any of them (F-6).

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-31
"""

from alembic import op

from iotnexus.db.migration_helpers import APP, grant, reset

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE user_mfa_totp (
            user_id uuid PRIMARY KEY REFERENCES users (id) ON DELETE CASCADE,
            secret_enc bytea NOT NULL CHECK (length(secret_enc) BETWEEN 40 AND 128),
            key_id smallint NOT NULL CHECK (key_id >= 1),
            confirmed_at timestamptz,
            last_used_step bigint CHECK (last_used_step >= 0),
            created_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    reset("user_mfa_totp")
    grant("user_mfa_totp", APP, "SELECT", "INSERT", "DELETE")
    grant("user_mfa_totp", APP, "UPDATE (secret_enc, key_id, confirmed_at, last_used_step, created_at)")

    op.execute(
        """
        CREATE TABLE user_recovery_codes (
            id uuid PRIMARY KEY DEFAULT uuidv7(),
            user_id uuid NOT NULL REFERENCES users (id) ON DELETE CASCADE,
            code_hmac bytea NOT NULL CHECK (length(code_hmac) = 32),
            created_at timestamptz NOT NULL DEFAULT now(),
            used_at timestamptz,
            UNIQUE (user_id, code_hmac)
        )
        """
    )
    reset("user_recovery_codes")
    grant("user_recovery_codes", APP, "SELECT", "INSERT", "DELETE", "UPDATE (used_at)")

    op.execute(
        """
        CREATE TABLE mfa_enrollment_tokens (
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
    op.execute("CREATE INDEX mfa_enrollment_tokens_user_idx ON mfa_enrollment_tokens (user_id)")
    reset("mfa_enrollment_tokens")
    grant("mfa_enrollment_tokens", APP, "SELECT", "INSERT", "DELETE", "UPDATE (used_at)")


def downgrade() -> None:
    op.execute("DROP TABLE mfa_enrollment_tokens")
    op.execute("DROP TABLE user_recovery_codes")
    op.execute("DROP TABLE user_mfa_totp")
