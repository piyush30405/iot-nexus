"""Write the OpenAPI 3.1 contract to contracts/openapi/v1.json (API_SPEC: committed and diffed in CI).

Uses fake, test-only settings: nothing connects to a database and no real key is involved.
Usage: uv run python tools/export_openapi.py [--check]
"""

import json
import sys
from pathlib import Path

from pydantic import SecretStr

from iotnexus.api.app import create_app
from iotnexus.config import Settings
from iotnexus.identity.passwords import Passwords, make_hasher

TARGET = Path(__file__).resolve().parents[2] / "contracts" / "openapi" / "v1.json"
FAKE_KEY_A = "ZmFrZS1vcGVuYXBpLWV4cG9ydC1rZXktYS0wMTIzNDU"  # fake, never a real secret
FAKE_KEY_B = "ZmFrZS1vcGVuYXBpLWV4cG9ydC1rZXktYi0wMTIzNDU"  # fake, never a real secret


def render() -> str:
    settings = Settings(
        env="test",
        db_app_password=SecretStr("unused"),
        data_key=SecretStr(FAKE_KEY_A),
        session_key=SecretStr(FAKE_KEY_B),
    )
    app = create_app(
        settings, "api", passwords=Passwords(make_hasher("test", fast_for_tests=True), frozenset({"x"}))
    )
    return json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n"


def main() -> int:
    current = render()
    if "--check" in sys.argv:
        committed = TARGET.read_text(encoding="utf-8") if TARGET.exists() else ""
        if committed != current:
            print("contracts/openapi/v1.json is out of date: run tools/export_openapi.py and review the diff")
            return 1
        print("OpenAPI contract up to date")
        return 0
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.write_text(current, encoding="utf-8", newline="\n")
    print(f"wrote {TARGET.relative_to(TARGET.parents[2])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
