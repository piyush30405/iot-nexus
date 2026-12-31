"""Liveness vs readiness (FR-OPS-002). /healthz never touches dependencies; /readyz does."""

from collections.abc import Awaitable, Callable

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from iotnexus.db.readiness import is_ready

ReadinessCheck = Callable[[], Awaitable[dict[str, str]]]


def build_health_router(role: str, readiness: ReadinessCheck) -> APIRouter:
    router = APIRouter()

    @router.get("/healthz", include_in_schema=False)
    async def healthz() -> dict[str, str]:
        return {"status": "ok", "role": role}

    @router.get("/readyz", include_in_schema=False)
    async def readyz() -> JSONResponse:
        checks = await readiness()
        ready = is_ready(checks)
        body = {"status": "ready" if ready else "not_ready", "role": role, "checks": checks}
        return JSONResponse(body, status_code=200 if ready else 503)

    return router
