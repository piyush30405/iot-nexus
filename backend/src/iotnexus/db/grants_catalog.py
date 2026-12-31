"""Catalogue checks for privileges (PHASE_2_PLAN F-6; conditions P2-4, P2-6, P2-7).

- The platform (BYPASSRLS) role must not read credential tables, and may read only listed `users` columns.
- The app role must not UPDATE, DELETE or TRUNCATE the audit log (append-only, TH-20).
- Every SECURITY DEFINER function has a fixed search_path, no PUBLIC EXECUTE, and is owned by iotn_definer.
Tables that do not exist yet are skipped; the migration tests assert they exist once created.
"""

from sqlalchemy import Connection, text

CREDENTIAL_TABLES = (
    "user_sessions",
    "auth_throttle",
    "user_mfa_totp",
    "user_recovery_codes",
    "mfa_enrollment_tokens",
    "password_reset_tokens",
)
PLATFORM_USER_COLUMNS = frozenset(
    {"id", "email", "display_name", "status", "is_platform_admin", "created_at"}
)
APPEND_ONLY_TABLES = ("audit_events",)
_FORBIDDEN_ON_APPEND_ONLY = ("UPDATE", "DELETE", "TRUNCATE")


def _exists(conn: Connection, table: str) -> bool:
    return bool(
        conn.execute(text("SELECT to_regclass(:t) IS NOT NULL"), {"t": f"public.{table}"}).scalar_one()
    )


def find_grant_violations(conn: Connection) -> list[str]:
    problems: list[str] = []
    for table in CREDENTIAL_TABLES:
        if not _exists(conn, table):
            continue
        for priv in ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES"):
            if conn.execute(
                text("SELECT has_table_privilege('iotn_platform', :t, :p)"),
                {"t": f"public.{table}", "p": priv},
            ).scalar_one():
                problems.append(f"iotn_platform has {priv} on {table}")
        if conn.execute(
            text("SELECT has_any_column_privilege('iotn_platform', :t, 'SELECT')"), {"t": f"public.{table}"}
        ).scalar_one():
            problems.append(f"iotn_platform can select columns of {table}")
    if _exists(conn, "users"):
        cols = conn.execute(
            text(
                "SELECT attname FROM pg_attribute WHERE attrelid = 'public.users'::regclass "
                "AND attnum > 0 AND NOT attisdropped"
            )
        ).scalars()
        for col in cols:
            readable = conn.execute(
                text("SELECT has_column_privilege('iotn_platform', 'public.users', :c, 'SELECT')"), {"c": col}
            ).scalar_one()
            if readable and col not in PLATFORM_USER_COLUMNS:
                problems.append(f"iotn_platform can select users.{col}")
    for table in APPEND_ONLY_TABLES:
        if not _exists(conn, table):
            continue
        for priv in _FORBIDDEN_ON_APPEND_ONLY:
            if conn.execute(
                text("SELECT has_table_privilege('iotn_app', :t, :p)"), {"t": f"public.{table}", "p": priv}
            ).scalar_one():
                problems.append(f"iotn_app has {priv} on {table}")
    return problems


_DEFINERS = text(
    """
    SELECT p.oid::regprocedure::text AS sig, pg_get_userbyid(p.proowner) AS owner, p.proconfig,
           has_function_privilege('public', p.oid, 'EXECUTE') AS public_exec
    FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
    WHERE n.nspname = 'public' AND p.prosecdef
    ORDER BY 1
    """
)


def find_definer_violations(conn: Connection) -> list[str]:
    problems = []
    for r in conn.execute(_DEFINERS):
        config = r.proconfig or []
        if not any(c.startswith("search_path=") for c in config):
            problems.append(f"{r.sig}: no fixed search_path")
        if r.public_exec:
            problems.append(f"{r.sig}: PUBLIC can EXECUTE")
        if r.owner != "iotn_definer":  # NOLOGIN, BYPASSRLS, column-limited (D-27)
            problems.append(f"{r.sig}: owned by {r.owner}")
    return problems


def definer_functions(conn: Connection) -> list[str]:
    return [r.sig for r in conn.execute(_DEFINERS)]
