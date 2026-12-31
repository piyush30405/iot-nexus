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
from iotnexus.api.routes import auth as auth_routes
from iotnexus.api.routes import mfa as mfa_routes
from iotnexus.clock import Clock, SystemClock
from iotnexus.config import Settings
from iotnexus.db.engine import create_engine_for
from iotnexus.db.migrate import head_revision
from iotnexus.db.readiness import check_database
from iotnexus.identity.crypto import SeedCipher
from iotnexus.identity.mfa import MfaService
from iotnexus.identity.passwords import Passwords, load_denylist, make_hasher
from iotnexus.identity.service import IdentityService, Principal
from iotnexus.identity.throttle import Throttle
from iotnexus.observability import HTTP_DURATION, HTTP_REQUESTS
from iotnexus.ops.health import build_health_router
from iotnexus.orgs.memberships import user_memberships
from iotnexus.orgs.policy import requires_mfa

REQUEST_ID = re.compile(r"[A-Za-z0-9-]{8,64}")
log = structlog.get_logger()


def build_services(
    settings: Settings, db: AsyncEngine, clock: Clock | None = None, passwords: Passwords | None = None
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
    trusted = [ipaddress.ip_network(c, strict=False) for c in settings.trusted_proxy_cidrs]
    return Services(
        settings=settings, identity=identity, mfa=mfa, session_key=session_key, trusted_proxies=trusted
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

    app.include_router(build_health_router(role, readiness))
    if role == "api":
        app.state.services = build_services(settings, db, clock, passwords)
        app.include_router(auth_routes.router)
        app.include_router(mfa_routes.router)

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
