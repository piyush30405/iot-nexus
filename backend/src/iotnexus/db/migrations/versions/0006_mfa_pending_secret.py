"""MFA: hold a pending (unconfirmed) seed next to the confirmed one, so replacing an authenticator never
removes the working factor before the new one is proven (C-6.1, D-29, D-31).

`secret_enc` (confirmed) becomes nullable; at least one of the two must be present. A user is enrolled
iff `secret_enc` and `confirmed_at` are both set.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-31
"""

from alembic import op

from iotnexus.db.migration_helpers import APP, grant

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE user_mfa_totp
            ALTER COLUMN secret_enc DROP NOT NULL,
            ADD COLUMN pending_secret_enc bytea CHECK (length(pending_secret_enc) BETWEEN 40 AND 128),
            ADD COLUMN pending_created_at timestamptz,
            ADD CONSTRAINT user_mfa_totp_has_secret
                CHECK (secret_enc IS NOT NULL OR pending_secret_enc IS NOT NULL),
            ADD CONSTRAINT user_mfa_totp_confirmed_has_secret
                CHECK (confirmed_at IS NULL OR secret_enc IS NOT NULL)
        """
    )
    grant("user_mfa_totp", APP, "UPDATE (pending_secret_enc, pending_created_at)")


def downgrade() -> None:
    op.execute("DELETE FROM user_mfa_totp WHERE secret_enc IS NULL")
    op.execute(
        """
        ALTER TABLE user_mfa_totp
            DROP CONSTRAINT user_mfa_totp_confirmed_has_secret,
            DROP CONSTRAINT user_mfa_totp_has_secret,
            DROP COLUMN pending_created_at,
            DROP COLUMN pending_secret_enc,
            ALTER COLUMN secret_enc SET NOT NULL
        """
    )
