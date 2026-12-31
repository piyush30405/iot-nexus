"""Helpers for explicit, least-privilege grants in migrations (PHASE_2_PLAN F-6, P2-6, P2-7).

Migration 0001 sets broad default privileges. Every Phase 2 table therefore starts by revoking them, then
grants exactly what each role needs (often column by column). The grants catalogue test checks the result.
"""

from alembic import op

APP, PLATFORM, DEFINER = "iotn_app", "iotn_platform", "iotn_definer"


def reset(table: str) -> None:
    op.execute(f"REVOKE ALL ON TABLE {table} FROM {APP}, {PLATFORM}, PUBLIC")


def grant(table: str, role: str, *privileges: str) -> None:
    op.execute(f"GRANT {', '.join(privileges)} ON TABLE {table} TO {role}")


def enable_rls(table: str, using: str) -> None:
    """ENABLE + FORCE RLS with the org_isolation policy (ADR-0005 layer 3, P2-5)."""
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY org_isolation ON {table} USING ({using}) WITH CHECK ({using})")


def definer_function(signature: str, body: str) -> None:
    """A SECURITY DEFINER function owned by iotn_definer, executable only by iotn_app (P2-4)."""
    op.execute(body)
    # ALTER OWNER needs CREATE on the schema for the new owner; grant it only for this statement.
    op.execute(f"GRANT CREATE ON SCHEMA public TO {DEFINER}")
    op.execute(f"ALTER FUNCTION {signature} OWNER TO {DEFINER}")
    op.execute(f"REVOKE CREATE ON SCHEMA public FROM {DEFINER}")
    op.execute(f"REVOKE ALL ON FUNCTION {signature} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {signature} TO {APP}")
