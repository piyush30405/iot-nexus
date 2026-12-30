"""Baseline: default privileges for app/platform roles and the tenant-context helper (ADR-0005).

Revision ID: 0001
Revises:
Create Date: 2026-12-30
"""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Tables created later by iotn_owner get DML for the app role and read-only access for the platform role.
    op.execute(
        "ALTER DEFAULT PRIVILEGES FOR ROLE iotn_owner IN SCHEMA public "
        "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO iotn_app"
    )
    op.execute(
        "ALTER DEFAULT PRIVILEGES FOR ROLE iotn_owner IN SCHEMA public "
        "GRANT USAGE, SELECT ON SEQUENCES TO iotn_app"
    )
    op.execute(
        "ALTER DEFAULT PRIVILEGES FOR ROLE iotn_owner IN SCHEMA public "
        "GRANT SELECT ON TABLES TO iotn_platform"
    )
    # alembic_version exists before this migration runs; readiness needs to read it.
    op.execute("GRANT SELECT ON alembic_version TO iotn_app, iotn_platform")
    # Used by every org_isolation policy: an unset or empty setting yields NULL, which matches no rows.
    op.execute(
        """
        CREATE FUNCTION iotn_current_org() RETURNS uuid
        LANGUAGE sql STABLE PARALLEL SAFE
        SET search_path = pg_catalog
        AS $$ SELECT nullif(current_setting('app.org_id', true), '')::uuid $$
        """
    )
    op.execute("REVOKE ALL ON FUNCTION iotn_current_org() FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION iotn_current_org() TO iotn_app, iotn_platform")


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS iotn_current_org()")
    op.execute("REVOKE SELECT ON alembic_version FROM iotn_app, iotn_platform")
    op.execute(
        "ALTER DEFAULT PRIVILEGES FOR ROLE iotn_owner IN SCHEMA public "
        "REVOKE SELECT ON TABLES FROM iotn_platform"
    )
    op.execute(
        "ALTER DEFAULT PRIVILEGES FOR ROLE iotn_owner IN SCHEMA public "
        "REVOKE USAGE, SELECT ON SEQUENCES FROM iotn_app"
    )
    op.execute(
        "ALTER DEFAULT PRIVILEGES FOR ROLE iotn_owner IN SCHEMA public "
        "REVOKE SELECT, INSERT, UPDATE, DELETE ON TABLES FROM iotn_app"
    )
