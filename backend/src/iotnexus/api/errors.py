"""Consistent error envelope (API_SPEC §2). Messages never include internals or input values."""

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from iotnexus.errors import DomainError

HTTP_CODES = {
    400: ("bad_request", "The request is invalid."),
    401: ("not_authenticated", "Authentication is required."),
    403: ("permission_denied", "You do not have permission for this action."),
    404: ("resource_not_found", "Resource not found."),
    405: ("method_not_allowed", "Method not allowed."),
    429: ("rate_limited", "Too many requests."),
}


def error_response(
    status: int, code: str, message: str, request_id: str, details: list[dict[str, str]] | None = None
) -> JSONResponse:
    body: dict[str, Any] = {"error": {"code": code, "message": message, "request_id": request_id}}
    if details:
        body["error"]["details"] = details
    return JSONResponse(body, status_code=status, headers={"X-Request-ID": request_id})


def _request_id(request: Request) -> str:
    return str(getattr(request.state, "request_id", "unknown"))


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code, message = HTTP_CODES.get(exc.status_code, ("error", "The request could not be completed."))
        return error_response(exc.status_code, code, message, _request_id(request))

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        details = [
            {
                "field": ".".join(str(p) for p in err.get("loc", ()) if p != "body"),
                "issue": str(err.get("type")),
            }
            for err in exc.errors()
        ]
        return error_response(
            422, "validation_failed", "The request failed validation.", _request_id(request), details
        )

    @app.exception_handler(DomainError)
    async def domain_error(request: Request, exc: DomainError) -> JSONResponse:
        details = [{"field": f, "issue": i} for f, i in exc.details] or None
        response = error_response(exc.status, exc.code, exc.text, _request_id(request), details)
        if exc.retry_after_s is not None:
            response.headers["Retry-After"] = str(max(1, exc.retry_after_s))
        return response
