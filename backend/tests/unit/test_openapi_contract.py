"""Contract test (TEST_STRATEGY §2 "Contract"; PHASE_2_PLAN F-14): the committed OpenAPI document equals the
one the code generates, so every API change shows up as a reviewed diff of contracts/openapi/v1.json."""

import importlib.util
import json
from pathlib import Path

TOOL = Path(__file__).resolve().parents[2] / "tools" / "export_openapi.py"


def load_tool():  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location("export_openapi", TOOL)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_committed_contract_matches_the_code() -> None:
    tool = load_tool()
    assert tool.TARGET.exists(), "run: uv run python tools/export_openapi.py"
    assert tool.TARGET.read_text(encoding="utf-8") == tool.render(), "contract drift: re-export and review"


def test_contract_never_exposes_secret_fields_in_responses() -> None:
    doc = json.loads(load_tool().render())
    schemas = doc["components"]["schemas"]
    forbidden = {"password_hash", "token_hash", "secret_enc", "code_hmac", "pending_secret_enc"}
    for name, schema in schemas.items():
        assert not forbidden & set(schema.get("properties", {})), name
    assert {"/api/v1/invitations/preview", "/api/v1/invitations/accept"} <= set(doc["paths"])
    assert not any("{token}" in p for p in doc["paths"]), "tokens must never be path parameters (P2-11)"
