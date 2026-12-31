"""T-OPS-002 (liveness vs readiness, unreachable DB), error envelope, request ids, T-OPS-004 metrics."""

from collections.abc import Iterator

import pytest
import structlog.testing
from fastapi.testclient import TestClient
from prometheus_client import REGISTRY, generate_latest
from pydantic import SecretStr

from iotnexus.api.app import create_app
from iotnexus.config import Settings
from iotnexus.identity.passwords import Passwords, make_hasher

# Fake, test-only 256-bit keys (base64url). Never used outside tests.
TEST_KEY_A = "dGVzdC1rZXktYS0wMTIzNDU2Nzg5YWJjZGVmZ2hpams"
TEST_KEY_B = "dGVzdC1rZXktYi0wMTIzNDU2Nzg5YWJjZGVmZ2hpams"
DENY = frozenset({"password1234"})


@pytest.fixture
def client() -> Iterator[TestClient]:
    # Port 1 on loopback: nothing listens, so the database is reliably unreachable.
    settings = Settings(
        env="test",
        db_host="127.0.0.1",
        db_port=1,
        db_app_password=SecretStr("unused"),
        db_connect_timeout_s=1,
        data_key=SecretStr(TEST_KEY_A),
        session_key=SecretStr(TEST_KEY_B),
    )
    app = create_app(
        settings, role="api", passwords=Passwords(make_hasher("test", fast_for_tests=True), DENY)
    )

    @app.get("/_test/boom")
    async def boom() -> None:
        raise RuntimeError("secret internal detail")

    @app.get("/_test/items/{item_id}")
    async def item(item_id: int) -> dict[str, int]:
        return {"item_id": item_id}

    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


def test_healthz_is_ok_without_dependencies(client: TestClient) -> None:
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "role": "api"}


def test_readyz_fails_when_database_unreachable(client: TestClient) -> None:
    with structlog.testing.capture_logs() as logs:
        r = client.get("/readyz")
    # Fails for the right reason: connection refused, not a driver or event-loop error.
    assert [e["error_class"] for e in logs if e["event"] == "readiness.database_unreachable"] == [
        "OperationalError"
    ]
    assert r.status_code == 503
    assert r.json()["checks"] == {"database": "unreachable"}
    assert "127.0.0.1" not in r.text  # no connection details leak


def test_unknown_route_uses_error_envelope_and_echoes_request_id(client: TestClient) -> None:
    r = client.get("/nope", headers={"X-Request-ID": "abc-12345"})
    assert r.status_code == 404
    assert r.headers["X-Request-ID"] == "abc-12345"
    assert r.json() == {
        "error": {"code": "resource_not_found", "message": "Resource not found.", "request_id": "abc-12345"}
    }


def test_invalid_request_id_is_replaced(client: TestClient) -> None:
    r = client.get("/healthz", headers={"X-Request-ID": "bad id!"})
    assert r.headers["X-Request-ID"] != "bad id!"
    assert len(r.headers["X-Request-ID"]) == 32


def test_validation_error_envelope_does_not_echo_input(client: TestClient) -> None:
    r = client.get("/_test/items/not-a-number")
    assert r.status_code == 422
    body = r.json()["error"]
    assert body["code"] == "validation_failed"
    assert body["details"][0]["field"] == "path.item_id"
    assert "not-a-number" not in r.text


def test_unhandled_error_returns_generic_500(client: TestClient) -> None:
    r = client.get("/_test/boom")
    assert r.status_code == 500
    assert r.json()["error"]["code"] == "internal_error"
    assert "secret internal detail" not in r.text


def test_metrics_use_route_templates_and_are_not_public(client: TestClient) -> None:
    client.get("/_test/items/42")
    assert client.get("/metrics").status_code == 404  # metrics live on the internal port only
    exposition = generate_latest(REGISTRY).decode()
    assert 'route="/_test/items/{item_id}"' in exposition
    assert 'route="/_test/items/42"' not in exposition  # no raw paths (cardinality, privacy)
    assert "http_request_duration_seconds_bucket" in exposition
