"""Tenancy: organisations, memberships, invitations, RLS and the definer lookups (ADR-0005, D-27).

- `organizations`, `memberships`, `invitations`: ENABLE + FORCE RLS (P2-5). Organisations are visible only
  as the current org; members and invitations only within it.
- Cross-org lookups go through SECURITY DEFINER functions owned by the NOLOGIN, BYPASSRLS role
  `iotn_definer`, which may read only the columns granted below. EXECUTE is limited to iotn_app and every
  function has a fixed search_path (P2-4). They return the minimum needed and nothing secret.
- Platform role: reads org metadata and memberships; creates orgs and admin invitations; never reads
  invitation token hashes (P2-11).

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-31
"""

from alembic import op

from iotnexus.db.migration_helpers import APP, DEFINER, PLATFORM, definer_function, enable_rls, grant, reset

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

ROLES = "'org_admin', 'engineer', 'operator', 'analyst'"


def upgrade() -> None:
    op.execute(
        """
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'iotn_definer') THEN
            RAISE EXCEPTION 'role iotn_definer missing: run infra/postgres/init/02-definer-role.sh';
          END IF;
        END $$
        """
    )
    op.execute(f"GRANT USAGE ON SCHEMA public TO {DEFINER}")

    op.execute(
        """
        CREATE TABLE organizations (
            id uuid PRIMARY KEY DEFAULT uuidv7(),
            name text NOT NULL CHECK (length(name) BETWEEN 1 AND 100),
            slug text NOT NULL UNIQUE CHECK (slug ~ '^[a-z0-9][a-z0-9-]{1,62}$'),
            status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'suspended')),
            settings jsonb NOT NULL DEFAULT '{}'::jsonb
                CHECK (jsonb_typeof(settings) = 'object' AND pg_column_size(settings) <= 8192),
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    enable_rls("organizations", "id = iotn_current_org()")
    reset("organizations")
    grant("organizations", APP, "SELECT", "UPDATE (name, settings, updated_at)")
    grant("organizations", PLATFORM, "SELECT", "INSERT (name, slug)", "UPDATE (status, updated_at)")
    grant("organizations", DEFINER, "SELECT (id, name, status)")

    op.execute(
        f"""
        CREATE TABLE memberships (
            id uuid PRIMARY KEY DEFAULT uuidv7(),
            organization_id uuid NOT NULL REFERENCES organizations (id),
            user_id uuid NOT NULL REFERENCES users (id),
            role text NOT NULL CHECK (role IN ({ROLES})),
            status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'deactivated')),
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (organization_id, user_id),
            UNIQUE (organization_id, id)
        )
        """
    )
    op.execute("CREATE INDEX memberships_active_user_idx ON memberships (user_id) WHERE status = 'active'")
    enable_rls("memberships", "organization_id = iotn_current_org()")
    reset("memberships")
    grant("memberships", APP, "SELECT", "INSERT (organization_id, user_id, role)")
    grant("memberships", APP, "UPDATE (role, status, updated_at)")
    grant("memberships", PLATFORM, "SELECT (id, organization_id, user_id, role, status)")
    grant("memberships", DEFINER, "SELECT (id, organization_id, user_id, role, status)")

    op.execute(
        f"""
        CREATE TABLE invitations (
            id uuid PRIMARY KEY DEFAULT uuidv7(),
            organization_id uuid NOT NULL REFERENCES organizations (id),
            email citext NOT NULL CHECK (length(email) <= 254),
            role text NOT NULL CHECK (role IN ({ROLES})),
            token_hash bytea NOT NULL UNIQUE CHECK (length(token_hash) = 32),
            invited_by uuid NOT NULL REFERENCES users (id),
            created_at timestamptz NOT NULL DEFAULT now(),
            expires_at timestamptz NOT NULL,
            accepted_at timestamptz,
            accepted_user_id uuid REFERENCES users (id),
            revoked_at timestamptz,
            delivery_status text NOT NULL DEFAULT 'pending'
                CHECK (delivery_status IN ('pending', 'sent', 'failed')),
            UNIQUE (organization_id, id),
            CHECK (accepted_at IS NULL OR revoked_at IS NULL)
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX invitations_one_open_per_email ON invitations (organization_id, email) "
        "WHERE accepted_at IS NULL AND revoked_at IS NULL"
    )
    enable_rls("invitations", "organization_id = iotn_current_org()")
    reset("invitations")
    grant(
        "invitations",
        APP,
        "SELECT",
        "INSERT (organization_id, email, role, token_hash, invited_by, expires_at)",
        "UPDATE (token_hash, expires_at, accepted_at, accepted_user_id, revoked_at, delivery_status)",
    )
    cols = "id, organization_id, email, role, invited_by, created_at, expires_at, accepted_at, revoked_at"
    grant(
        "invitations",
        PLATFORM,
        f"SELECT ({cols}, delivery_status)",
        "INSERT (organization_id, email, role, token_hash, invited_by, expires_at)",
        "UPDATE (delivery_status)",
    )
    grant("invitations", DEFINER, f"SELECT ({cols}, token_hash)")

    # D-27 / S-1: one user's active memberships across orgs (session listing, MFA requirement).
    definer_function(
        "iotn_user_memberships(uuid)",
        """
        CREATE FUNCTION iotn_user_memberships(p_user_id uuid)
        RETURNS TABLE (organization_id uuid, organization_name text, organization_status text,
                       membership_id uuid, role text)
        LANGUAGE sql STABLE SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
            SELECT o.id, o.name, o.status, m.id, m.role
            FROM public.memberships m JOIN public.organizations o ON o.id = m.organization_id
            WHERE m.user_id = p_user_id AND m.status = 'active'
            ORDER BY o.name, o.id
        $$
        """,
    )
    # D-27 / S-1: the membership behind one tenant request (TenantContext resolution).
    definer_function(
        "iotn_membership_for(uuid, uuid)",
        """
        CREATE FUNCTION iotn_membership_for(p_user_id uuid, p_org_id uuid)
        RETURNS TABLE (membership_id uuid, role text, organization_status text)
        LANGUAGE sql STABLE SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
            SELECT m.id, m.role, o.status
            FROM public.memberships m JOIN public.organizations o ON o.id = m.organization_id
            WHERE m.user_id = p_user_id AND m.organization_id = p_org_id AND m.status = 'active'
        $$
        """,
    )
    # DATA_MODEL §3.1: invitation preview/accept by token hash, before any org context exists.
    definer_function(
        "iotn_invitation_by_token_hash(bytea)",
        """
        CREATE FUNCTION iotn_invitation_by_token_hash(p_token_hash bytea)
        RETURNS TABLE (invitation_id uuid, organization_id uuid, organization_name text,
                       organization_status text, email citext, role text, expires_at timestamptz,
                       accepted_at timestamptz, revoked_at timestamptz)
        LANGUAGE sql STABLE SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
            SELECT i.id, i.organization_id, o.name, o.status, i.email, i.role,
                   i.expires_at, i.accepted_at, i.revoked_at
            FROM public.invitations i JOIN public.organizations o ON o.id = i.organization_id
            WHERE i.token_hash = p_token_hash AND length(p_token_hash) = 32
        $$
        """,
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION iotn_invitation_by_token_hash(bytea)")
    op.execute("DROP FUNCTION iotn_membership_for(uuid, uuid)")
    op.execute("DROP FUNCTION iotn_user_memberships(uuid)")
    op.execute("DROP TABLE invitations")
    op.execute("DROP TABLE memberships")
    op.execute("DROP TABLE organizations")
    op.execute(f"REVOKE USAGE ON SCHEMA public FROM {DEFINER}")
