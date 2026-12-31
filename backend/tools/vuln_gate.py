"""Mandatory vulnerability gate (D-25). Re-scans the pinned images with docker scout and evaluates them.

Usage (from backend/):
  uv run python tools/vuln_gate.py --target local      # reviewed findings only; fails on new, unreviewed CVEs
  uv run python tools/vuln_gate.py --target nonlocal --deploy-images timescaledb,mosquitto,backend
                                                      # REQUIRED before any deployment off this machine;
                                                      # list exactly the images being deployed
Exit code 0 = pass, 1 = gate failed, 2 = scan or usage error (e.g. unknown image name).
"""

import argparse
import json
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

from iotnexus.ops.vuln_gate import evaluate, parse_sarif

REPO = Path(__file__).resolve().parents[2]
EXCEPTIONS = REPO / "docs" / "security" / "vulnerability-exceptions.json"


def images() -> dict[str, str]:
    lock = dict(
        line.split("=", 1)
        for line in (REPO / "infra" / "versions.lock").read_text(encoding="utf-8").splitlines()
        if line and not line.startswith("#")
    )
    return {
        "timescaledb": lock["postgres_image"],
        "mosquitto": lock["mosquitto_image"],
        "mailpit": lock["mailpit_image"],
        "backend": "iotnexus-backend:local",
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", choices=["local", "nonlocal"], required=True)
    parser.add_argument(
        "--deploy-images", default="", help="comma-separated images being deployed (nonlocal)"
    )
    args = parser.parse_args()
    deployed = frozenset(i.strip() for i in args.deploy_images.split(",") if i.strip())
    unknown = sorted(deployed - images().keys())
    if unknown:
        print(f"unknown image name(s) {unknown}; known: {sorted(images())}", file=sys.stderr)
        return 2
    exceptions = json.loads(EXCEPTIONS.read_text(encoding="utf-8"))
    findings = []
    with tempfile.TemporaryDirectory() as tmp:
        for name, ref in images().items():
            out = Path(tmp) / f"{name}.sarif.json"
            cmd = ["docker", "scout", "cves", "--only-severity", "critical,high", "--format", "sarif",
                   "--output", str(out), ref]  # fmt: skip
            if subprocess.run(cmd, capture_output=True, check=False).returncode != 0 or not out.exists():  # noqa: S603
                print(f"scan failed for {name}; the gate cannot pass without a scan", file=sys.stderr)
                return 2
            findings += parse_sarif(name, json.loads(out.read_text(encoding="utf-8")))
    result = evaluate(findings, exceptions, args.target, date.today(), deployed)
    print(f"target={args.target} gated_findings={result.gated_findings} passed={result.passed}")
    for problem in result.problems:
        print(f"  - {problem}")
    return 0 if result.passed else 1


if __name__ == "__main__":
    sys.exit(main())
