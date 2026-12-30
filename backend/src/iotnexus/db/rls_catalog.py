"""Catalogue checks behind T-IAM-003 and T-IAM-012 (ADR-0005): every tenant table is RLS-protected."""

from sqlalchemy import Connection, text

POLICY_NAME = "org_isolation"

_TENANT_TABLES = text(
    """
    SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity,
           EXISTS (SELECT 1 FROM pg_policy p WHERE p.polrelid = c.oid AND p.polname = :policy) AS has_policy
    FROM pg_class c
    JOIN pg_namespace n ON n.oid = c.relnamespace
    JOIN pg_attribute a ON a.attrelid = c.oid AND a.attname = 'organization_id' AND NOT a.attisdropped
    WHERE n.nspname = :schema AND c.relkind IN ('r', 'p')
    ORDER BY c.relname
    """
)


def tenant_tables(conn: Connection, schema: str = "public") -> list[str]:
    return [r.relname for r in conn.execute(_TENANT_TABLES, {"policy": POLICY_NAME, "schema": schema})]


def find_rls_violations(conn: Connection, schema: str = "public") -> list[str]:
    """Tables with an organization_id column that lack ENABLE + FORCE RLS or the org_isolation policy."""
    problems = []
    for r in conn.execute(_TENANT_TABLES, {"policy": POLICY_NAME, "schema": schema}):
        checks = (
            ("rls_enabled", r.relrowsecurity),
            ("rls_forced", r.relforcerowsecurity),
            ("org_isolation_policy", r.has_policy),
        )
        missing = [name for name, ok in checks if not ok]
        if missing:
            problems.append(f"{r.relname}: missing {', '.join(missing)}")
    return problems


def tables_visible_without_context(app_conn: Connection, tables: list[str]) -> list[str]:
    """Run as iotn_app with no app.org_id: any tenant table returning rows is a leak (deny by default)."""
    leaking = []
    for table in tables:
        quoted = app_conn.dialect.identifier_preparer.quote(table)
        # Identifier comes from the catalogue query above, quoted by the dialect; not user input.
        if app_conn.execute(text(f"SELECT count(*) FROM {quoted}")).scalar_one():  # noqa: S608
            leaking.append(table)
    return leaking
