"""Append-only audit log (FR-IAM-008, FR-ORG-005, TH-20, D-28, P2-7).

- iotn_app: INSERT and SELECT only. No UPDATE, DELETE or TRUNCATE (catalogue test).
- RLS ENABLE + FORCE: tenant rows are visible and insertable only within the current org.
- Org-less events (failed logins, platform actions; organization_id IS NULL) may be *inserted* by the app
  role and the CLI (iotn_owner), but are never readable through RLS: only the platform pool reads them.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-31
"""

from alembic import op

from iotnexus.db.migration_helpers import APP, PLATFORM, enable_rls, grant, reset

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE audit_events (
            id uuid PRIMARY KEY DEFAULT uuidv7(),
            organization_id uuid REFERENCES organizations (id),
            actor_type text NOT NULL CHECK (actor_type IN ('user', 'system', 'device', 'cli', 'anonymous')),
            actor_id uuid,
            action text NOT NULL CHECK (action ~ '^[a-z_]+(\\.[a-z_]+)+$' AND length(action) <= 64),
            target_type text CHECK (length(target_type) <= 40),
            target_id uuid,
            request_id text CHECK (length(request_id) <= 64),
            ip inet,
            details jsonb NOT NULL DEFAULT '{}'::jsonb
                CHECK (jsonb_typeof(details) = 'object' AND pg_column_size(details) <= 4096),
            occurred_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX audit_events_org_time_idx ON audit_events (organization_id, occurred_at DESC)")
    op.execute(
        "CREATE INDEX audit_events_org_action_time_idx "
        "ON audit_events (organization_id, action, occurred_at DESC)"
    )
    enable_rls("audit_events", "organization_id = iotn_current_org()")
    op.execute(
        "CREATE POLICY audit_global_insert ON audit_events FOR INSERT TO iotn_app, iotn_owner "
        "WITH CHECK (organization_id IS NULL)"
    )
    reset("audit_events")
    grant("audit_events", APP, "SELECT", "INSERT")
    grant("audit_events", PLATFORM, "SELECT")


def downgrade() -> None:
    op.execute("DROP TABLE audit_events")
