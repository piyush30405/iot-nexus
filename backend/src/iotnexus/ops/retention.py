"""Retention guard (C-12.8, T-OPS-009): the only supported way to change a hypertable retention policy.

Shortening retention permanently deletes data, so it requires an explicit user approval id.
"""

import re
from collections.abc import Callable
from typing import Any

from sqlalchemy import Connection, text

IDENTIFIER = re.compile(r"[a-z_][a-z0-9_]{0,62}")
APPROVAL_ID = re.compile(r"[A-Za-z0-9._:-]{2,64}")

AuditSink = Callable[[dict[str, Any]], None]


class RetentionReductionNotApproved(PermissionError):
    pass


def current_retention(conn: Connection, hypertable: str) -> str | None:
    row = conn.execute(
        text(
            "SELECT (config->>'drop_after') FROM timescaledb_information.jobs "
            "WHERE proc_name = 'policy_retention' AND hypertable_schema = 'public' AND hypertable_name = :t"
        ),
        {"t": hypertable},
    ).scalar_one_or_none()
    return None if row is None else str(row)


def set_retention(
    conn: Connection, hypertable: str, drop_after: str, approved_by_user: str | None, audit: AuditSink
) -> bool:
    """Set the retention interval. Returns True if it was a reduction. Caller owns the transaction."""
    if not IDENTIFIER.fullmatch(hypertable):
        raise ValueError("invalid hypertable name")
    if approved_by_user is not None and not APPROVAL_ID.fullmatch(approved_by_user):
        raise ValueError("invalid approval id")
    new = str(conn.execute(text("SELECT CAST(:v AS interval)::text"), {"v": drop_after}).scalar_one())
    current = current_retention(conn, hypertable)
    reduction = current is not None and bool(
        conn.execute(
            text("SELECT CAST(:n AS interval) < CAST(:c AS interval)"), {"n": new, "c": current}
        ).scalar_one()
    )
    if reduction and not approved_by_user:
        raise RetentionReductionNotApproved(
            f"shortening retention of {hypertable} from {current} to {new} deletes data permanently; "
            "pass the user's approval id (C-12.8)"
        )
    if current is not None:
        conn.execute(text("SELECT remove_retention_policy(CAST(:t AS regclass))"), {"t": hypertable})
    conn.execute(
        text("SELECT add_retention_policy(CAST(:t AS regclass), drop_after => CAST(:n AS interval))"),
        {"t": hypertable, "n": new},
    )
    audit(
        {
            "action": "retention.changed",
            "hypertable": hypertable,
            "from": current,
            "to": new,
            "reduction": reduction,
            "approved_by_user": approved_by_user,
        }
    )
    return reduction
