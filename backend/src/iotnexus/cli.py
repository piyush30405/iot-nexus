"""`iotnexus` command line: process roles, migrations and local tooling."""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import structlog

from iotnexus.config import Settings
from iotnexus.observability import configure_logging

ROLES = ("api", "ingest", "worker")


def _serve(role: str, settings: Settings) -> None:
    import uvicorn
    from prometheus_client import start_http_server

    from iotnexus.api.app import create_app

    if role == "api":
        settings.validate_for_api()  # fails closed before serving (C-6.1, P2-9)
    start_http_server(settings.metrics_port)  # internal port only; never published (ARCHITECTURE §9)
    # Raw access logs are off: paths can carry tokens. The app logs route templates instead.
    uvicorn.run(
        create_app(settings, role),
        host="0.0.0.0",  # noqa: S104 - must listen on the container network; host ports bind to 127.0.0.1
        port=settings.http_port,
        access_log=False,
        log_config=None,
    )


def _audit_to_log(event: dict[str, Any]) -> None:
    # shortcut: Phase 1 has no audit_events table; switch to the audit module's DB writer in Phase 2.
    structlog.get_logger().info("audit", **event)


def _read_password(from_stdin: bool) -> str:
    if from_stdin:
        return sys.stdin.readline().rstrip("\n")
    import getpass

    first = getpass.getpass("New password: ")
    if first != getpass.getpass("Repeat password: "):
        raise SystemExit("passwords do not match")
    return first


def _admin(args: argparse.Namespace, settings: Settings) -> int:
    from importlib.resources import files

    from iotnexus.errors import DomainError
    from iotnexus.identity.passwords import Passwords, load_denylist, make_hasher
    from iotnexus.mail import SmtpMailer
    from iotnexus.ops.admin_cli import (
        AdminCliError,
        create_platform_admin,
        print_bootstrap,
        reset_mfa,
        reset_password,
        set_user_status,
    )

    mailer = SmtpMailer(settings.smtp_host, settings.smtp_port, settings.mail_from, settings.smtp_timeout_s)
    try:
        if args.admin_cmd == "reset-password":
            reset_password(settings, args.email, mailer)
            print("reset link e-mailed; all sessions revoked")
            return 0
        if args.admin_cmd == "reset-mfa":
            link = reset_mfa(settings, args.email, mailer)
            print("MFA removed; all sessions revoked" + ("; enrolment link e-mailed" if link else ""))
            return 0
        if args.admin_cmd in ("deactivate-user", "reactivate-user"):
            status = "deactivated" if args.admin_cmd == "deactivate-user" else "active"
            set_user_status(settings, args.email, status)
            print(f"account {status}; all sessions revoked")
            return 0
    except (AdminCliError, DomainError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    denylist = load_denylist(Path(str(files("iotnexus.identity") / "data" / "common_passwords.txt")))
    passwords = Passwords(make_hasher(settings.env), denylist)
    try:
        result = create_platform_admin(
            settings, passwords, args.email, args.name, _read_password(args.password_stdin)
        )
    except (AdminCliError, DomainError) as exc:
        detail = getattr(exc, "details", None) or ""
        print(f"error: {exc} {detail}".strip(), file=sys.stderr)
        return 1
    print_bootstrap(result, settings.env)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="iotnexus")
    sub = parser.add_subparsers(dest="cmd", required=True)
    for role in ROLES:
        sub.add_parser(role, help=f"run the {role} process")
    db = sub.add_parser("db", help="schema migrations (runs as iotn_owner)").add_subparsers(
        dest="db_cmd", required=True
    )
    db.add_parser("upgrade")
    db.add_parser("downgrade").add_argument("revision")
    dev = sub.add_parser("dev", help="local development helpers").add_subparsers(
        dest="dev_cmd", required=True
    )
    init = dev.add_parser("init-secrets", help="create .env from .env.example with random secrets")
    init.add_argument("--example", type=Path, default=Path(".env.example"))
    init.add_argument("--target", type=Path, default=Path(".env"))
    init.add_argument(
        "--add-missing",
        action="store_true",
        help="append keys missing from an existing .env; never changes others",
    )
    admin = sub.add_parser("admin", help="platform administration (runs as iotn_owner)").add_subparsers(
        dest="admin_cmd", required=True
    )
    cpa = admin.add_parser("create-platform-admin", help="create a platform admin with TOTP enrolled")
    cpa.add_argument("--email", required=True)
    cpa.add_argument("--name", required=True)
    cpa.add_argument("--password-stdin", action="store_true", help="read the password from one stdin line")
    for name, help_text in (
        ("reset-password", "e-mail a one-time password reset link; revokes all sessions (D-30)"),
        ("reset-mfa", "remove a user's MFA; admins get a new enrolment link; revokes all sessions"),
        ("deactivate-user", "deactivate an account everywhere; revokes all sessions"),
        ("reactivate-user", "reactivate a deactivated account"),
    ):
        admin.add_parser(name, help=help_text).add_argument("--email", required=True)
    ops = sub.add_parser("ops", help="operations").add_subparsers(dest="ops_cmd", required=True)
    ret = ops.add_parser("retention-set", help="change a hypertable retention policy (C-12.8)")
    ret.add_argument("hypertable")
    ret.add_argument("drop_after", help="PostgreSQL interval, e.g. '30 days'")
    ret.add_argument(
        "--approved-by-user", default=None, help="user approval id; required to shorten retention"
    )
    args = parser.parse_args(argv)

    if args.cmd == "dev":
        from iotnexus.dev.secrets import add_missing_secrets, init_secrets

        if args.add_missing:
            added = add_missing_secrets(args.example, args.target)
            print(
                f"added {len(added)} keys to {args.target}: {', '.join(added) or 'none'} (values not shown)"
            )
            return 0
        try:
            count = init_secrets(args.example, args.target)
        except FileExistsError:
            print(f"{args.target} already exists; not overwriting it", file=sys.stderr)
            return 1
        print(f"wrote {args.target} with {count} generated secrets (values not shown)")
        return 0

    settings = Settings()
    if args.cmd == "admin":
        return _admin(args, settings)
    configure_logging(settings.log_level, args.cmd if args.cmd in ROLES else "cli")
    if args.cmd in ROLES:
        _serve(args.cmd, settings)
        return 0
    if args.cmd == "db":
        import logging

        from iotnexus.db import migrate

        # Alembic reports progress through stdlib logging (revision ids only, never connection details).
        logging.basicConfig(level=logging.INFO, format="%(name)s %(message)s")
        if args.db_cmd == "upgrade":
            migrate.upgrade(settings)
        else:
            migrate.downgrade(settings, args.revision)
        structlog.get_logger().info("db.migrated", command=args.db_cmd, head=migrate.head_revision())
        return 0
    if args.cmd == "ops":
        from sqlalchemy import create_engine

        from iotnexus.ops.retention import RetentionReductionNotApproved, set_retention

        engine = create_engine(settings.database_url("owner"))
        try:
            with engine.begin() as conn:
                set_retention(conn, args.hypertable, args.drop_after, args.approved_by_user, _audit_to_log)
        except RetentionReductionNotApproved as exc:
            print(str(exc), file=sys.stderr)
            return 2
        finally:
            engine.dispose()
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
