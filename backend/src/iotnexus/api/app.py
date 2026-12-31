"""Application factory shared by all process roles (ADR-0001).

Phase 1: every role serves only /healthz and /readyz.
Domain routes, ingestion and workers arrive in later phases.
"""

import re
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, Request, Response
from sqlalchemy.ext.asyncio import AsyncEngine

from iotnexus import __version__
from iotnexus.api.errors import error_response, install_error_handlers
from iotnexus.config import Settings
from iotnexus.db.engine import create_engine_for
from iotnexus.db.migrate import head_revision
from iotnexus.db.readiness import check_database
from iotnexus.observability import HTTP_DURATION, HTTP_REQUESTS
from iotnexus.ops.health import build_health_router

REQUEST_ID = re.compile(r"[A-Za-z0-9-]{8,64}")
log = structlog.get_logger()


def create_app(settings: Settings, role: str = "api", engine: AsyncEngine | None = None) -> FastAPI:
    db = engine or create_engine_for(settings, "app")
    expected_head = head_revision()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        log.info(
            "process.started",
            version=__version__,
            env=settings.env,
            note="Phase 1 skeleton: health/readiness only; no domain processing",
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
