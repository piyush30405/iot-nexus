"""Structured logging with secret redaction, and the Prometheus metric registry (ADR-0010, FR-OPS-003/004)."""

import logging
import re
from typing import Any

import structlog
from prometheus_client import Counter, Histogram
from structlog.typing import EventDict

SENSITIVE_KEY = re.compile(r"pass(word|wd)?|secret|token|authorization|cookie|api[_-]?key|credential", re.I)
REDACTED = "[REDACTED]"


def _redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            k: REDACTED if isinstance(k, str) and SENSITIVE_KEY.search(k) else _redact(v)
            for k, v in value.items()
        }
    if isinstance(value, list | tuple):
        return [_redact(v) for v in value]
    return value


def redact_processor(_logger: Any, _method: str, event_dict: EventDict) -> EventDict:
    redacted: EventDict = _redact(dict(event_dict))
    return redacted


def configure_logging(level: str, role: str) -> None:
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True, key="ts"),
            redact_processor,
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.getLevelNamesMapping()[level]),
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=False,
    )
    structlog.contextvars.bind_contextvars(process_role=role)


# Labels never carry tenant, device or user ids (ARCHITECTURE §9).
HTTP_REQUESTS = Counter("http_requests", "HTTP requests", ["route", "method", "status_class"])
HTTP_DURATION = Histogram("http_request_duration_seconds", "HTTP request duration", ["route", "method"])
