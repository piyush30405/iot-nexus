"""T-OPS-003: secrets never reach the logs."""

import json

import pytest
import structlog

from iotnexus.observability import REDACTED, configure_logging


def test_sensitive_keys_are_redacted_recursively(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO", "test")
    structlog.get_logger().info(
        "login.attempt",
        email="user@example.test",
        password="hunter2-very-secret",
        headers={"Authorization": "Bearer tok-abc", "Accept": "json"},
        items=[{"api_key": "k-123"}, {"note": "fine"}],
        session_token="sess-xyz",
    )
    out = capsys.readouterr().out
    for secret in ("hunter2-very-secret", "tok-abc", "k-123", "sess-xyz"):
        assert secret not in out
    event = json.loads(out.strip().splitlines()[-1])
    assert event["password"] == REDACTED
    assert event["headers"] == {"Authorization": REDACTED, "Accept": "json"}
    assert event["items"] == [{"api_key": REDACTED}, {"note": "fine"}]
    assert event["email"] == "user@example.test"
    assert event["process_role"] == "test"
