"""Application factory shared by all process roles (ADR-0001).

Every role serves /healthz and /readyz. The api role also serves the identity routes (Phase 2) and
refuses to start without valid keys (Settings.validate_for_api). Ingestion and workers arrive later.
"""

import ipaddress
import re
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from importlib.resources import files
from pathlib import Path

import structlog
from fastapi import FastAPI, Request, Response
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from iotnexus import __version__
from iotnexus.api.deps import Services
from iotnexus.api.errors import error_response, install_error_handlers
from iotnexus.api.routes import audit as audit_routes
from iotnexus.api.routes import auth as auth_routes
from iotnexus.api.routes import invitations as invitation_routes
from iotnexus.api.routes import mfa as mfa_routes
from iotnexus.api.routes import orgs as org_routes
from iotnexus.api.routes import platform as platform_routes
from iotnexus.clock import Clock, SystemClock
from iotnexus.config import Settings
from iotnexus.db.engine import create_engine_for
from iotnexus.db.migrate import head_revision
from iotnexus.db.readiness import check_database
from iotnexus.identity import users
from iotnexus.identity.crypto import SeedCipher
from iotnexus.identity.mfa import MfaService
from iotnexus.identity.passwords import Passwords, load_denylist, make_hasher
from iotnexus.identity.service import IdentityService, Principal
from iotnexus.identity.throttle import Throttle
from iotnexus.mail import Mailer, SmtpMailer
from iotnexus.observability import HTTP_DURATION, HTTP_REQUESTS
from iotnexus.ops.health import build_health_router
from iotnexus.ops.platform.wiring import build_platform_service
from iotnexus.orgs.invitations import InvitationService
from iotnexus.orgs.memberships import user_memberships
from iotnexus.orgs.policy import requires_mfa
from iotnexus.orgs.service import AfterCommit, OrgService

REQUEST_ID = re.compile(r"[A-Za-z0-9-]{8,64}")
log = structlog.get_logger()


def build_services(
    settings: Settings,
    db: AsyncEngine,
    clock: Clock | None = None,
    passwords: Passwords | None = None,
    mailer: Mailer | None = None,
) -> Services:
    settings.validate_for_api()
    session_key = settings.session_key_bytes()
    clock = clock or SystemClock()
    if passwords is None:
        denylist = load_denylist(Path(str(files("iotnexus.identity") / "data" / "common_passwords.txt")))
        passwords = Passwords(make_hasher(settings.env), denylist)
    identity = IdentityService(db, clock, passwords, Throttle(db, session_key))
    mfa = MfaService(
        identity,
        SeedCipher(settings.data_key_bytes()),
        mfa_requirement,
        enforce_for_admins=settings.require_admin_mfa,
    )
    mailer = mailer or SmtpMailer(
        settings.smtp_host, settings.smtp_port, settings.mail_from, settings.smtp_timeout_s
    )

    async def admin_without_mfa(conn: AsyncConnection, user_id: uuid.UUID) -> AfterCommit | None:
        """D-29: e-mail a single-use enrolment link to a newly promoted admin who has no MFA yet."""
        if await identity.mfa_enrolled(conn, user_id):
            return None
        user = await users.by_id(conn, user_id)
        if user is None:
            return None
        token = await mfa.issue_enrollment_token(conn, user_id)
        # Fragment, not query: the token never reaches server or proxy logs (P2-11).
        link = f"{settings.public_origin}/mfa/enroll#token={token}"

        async def send() -> None:
            await mailer.send(
                user.email,
                "IoT Nexus: set up multi-factor authentication",
                "You were given an administrator role.\n"
                "Set up multi-factor authentication within 30 minutes:\n"
                f"{link}\n\nIf you did not expect this, contact your organisation administrator.",
                template="mfa_enrollment",
            )

        return send

    orgs = OrgService(db, clock, admin_without_mfa)
    invitations = InvitationService(
        db,
        clock,
        mailer,
        settings.public_origin,
        identity.throttle,
        passwords,
        mfa.issue_enrollment_token,
        identity.mfa_enrolled,
    )
    trusted = [ipaddress.ip_network(c, strict=False) for c in settings.trusted_proxy_cidrs]
    return Services(
        settings=settings,
        identity=identity,
        mfa=mfa,
        orgs=orgs,
        invitations=invitations,
        mailer=mailer,
        session_key=session_key,
        trusted_proxies=trusted,
    )


async def mfa_requirement(conn: AsyncConnection, principal: Principal) -> bool:
    """AUTHZ §2.3: platform admin, or org-admin permissions in any org (computed per request)."""
    roles = [m.role for m in await user_memberships(conn, principal.user_id)]
    return requires_mfa(principal.user.is_platform_admin, roles)


def create_app(
    settings: Settings,
    role: str = "api",
    engine: AsyncEngine | None = None,
    *,
    clock: Clock | None = None,
    passwords: Passwords | None = None,
    mailer: Mailer | None = None,
    platform_engine_factory: Callable[[], AsyncEngine] | None = None,
) -> FastAPI:
    db = engine or create_engine_for(settings, "app")
    expected_head = head_revision()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        log.info(
            "process.started",
            version=__version__,
            env=settings.env,
            note="api: health, readiness and identity routes"
            if role == "api"
            else "health and readiness only",
        )
        yield
        platform = getattr(app.state, "platform", None)
        if platform is not None:
            await platform.dispose()
        await db.dispose()

    app = FastAPI(
        title="IoT Nexus API",
        version=__version__,
        lifespan=lifespan,
        docs_url="/api/v1/docs",
        openapi_url="/api/v1/openapi.json",
        redoc_url=None,
    )
    install_error_handlers(app)

    async def readiness() -> dict[str, str]:
        return await check_database(db, expected_head)

    app.state.readiness = readiness
    app.include_router(build_health_router(role, readiness))
    if role == "api":
        app.state.services = build_services(settings, db, clock, passwords, mailer)
        # Kept apart from `services` so only the platform router reaches it (P2-6).
        app.state.platform = build_platform_service(
            app.state.services.identity.clock,
            app.state.services.mailer,
            settings.public_origin,
            platform_engine_factory,
        )
        app.include_router(auth_routes.router)
        app.include_router(mfa_routes.router)
        app.include_router(org_routes.router)
        app.include_router(invitation_routes.org_router)
        app.include_router(invitation_routes.public_router)
        app.include_router(audit_routes.router)
        app.include_router(platform_routes.router)

    @app.middleware("http")
    async def request_context(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        incoming = request.headers.get("x-request-id", "")
        request_id = incoming if REQUEST_ID.fullmatch(incoming) else uuid.uuid4().hex
        request.state.request_id = request_id
        structlog.contextvars.bind_contextvars(request_id=request_id)
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            log.exception("http.unhandled_error")
            response = error_response(500, "internal_error", "An internal error occurred.", request_id)
        route = getattr(request.scope.get("route"), "path", "unmatched")  # template, never the raw path
        elapsed = time.perf_counter() - started
        HTTP_REQUESTS.labels(route, request.method, f"{response.status_code // 100}xx").inc()
        HTTP_DURATION.labels(route, request.method).observe(elapsed)
        response.headers["X-Request-ID"] = request_id
        log.info(
            "http.request",
            method=request.method,
            route=route,
            status=response.status_code,
            duration_ms=round(elapsed * 1000, 1),
        )
        structlog.contextvars.unbind_contextvars("request_id")
        return response

    return app
