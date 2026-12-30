"""Vulnerability gate (D-25, T-OPS-011): pure evaluation of image scan findings against reviewed exceptions.

- target "local": every critical/high finding must be covered by a reviewed exception (catches new CVEs
  that appeared since the last review) and the exception list must not have expired.
- target "nonlocal" (any deployment outside the development machine): no critical/high finding may remain
  unless it carries an explicit, unexpired non-local acceptance by the user. Dev-only images are excluded,
  and a non-local deployment must not include them.
"""

import re
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

Target = Literal["local", "nonlocal"]
GATED_SEVERITIES = {"CRITICAL", "HIGH"}


@dataclass(frozen=True)
class Finding:
    image: str
    cve: str
    severity: str
    package: str
    fixed_version: str


@dataclass(frozen=True)
class GateResult:
    passed: bool
    problems: list[str]
    gated_findings: int


def parse_sarif(image: str, sarif: dict[str, Any]) -> list[Finding]:
    """Extract findings from a `docker scout cves --format sarif` document."""
    run = sarif["runs"][0]
    rules = {r["id"]: r for r in run["tool"]["driver"]["rules"]}
    findings = []
    for result in run["results"]:
        props = rules[result["ruleId"]].get("properties", {})
        package = re.search(r"Package\s*:(\S+)", result["message"]["text"])
        findings.append(
            Finding(
                image=image,
                cve=result["ruleId"],
                severity=str(props.get("cvssV3_severity", "UNKNOWN")).upper(),
                package=package.group(1) if package else "unknown",
                fixed_version=str(props.get("fixed_version") or "not fixed"),
            )
        )
    return findings


def evaluate(findings: list[Finding], exceptions: dict[str, Any], target: Target, today: date) -> GateResult:
    gated = [f for f in findings if f.severity in GATED_SEVERITIES]
    problems: list[str] = []
    covered = {(e["image"], e["cve"]): e for e in exceptions.get("exceptions", [])}

    if target == "local":
        if date.fromisoformat(exceptions["expires"]) < today:
            problems.append(
                f"exception list expired on {exceptions['expires']}: re-scan and re-review (D-25)"
            )
        for f in gated:
            if (f.image, f.cve) not in covered:
                problems.append(
                    f"unreviewed {f.severity} {f.cve} in {f.image} ({f.package}); review before use"
                )
        return GateResult(not problems, problems, len(gated))

    dev_only = set(exceptions.get("dev_only_images", []))
    for f in gated:
        if f.image in dev_only:
            continue
        acceptance = covered.get((f.image, f.cve), {}).get("nonlocal_acceptance")
        if not acceptance:
            problems.append(
                f"{f.severity} {f.cve} in {f.image} ({f.package}, fix: {f.fixed_version}) blocks deployment"
            )
        elif date.fromisoformat(acceptance["expires"]) < today:
            problems.append(
                f"non-local acceptance of {f.cve} in {f.image} expired on {acceptance['expires']}"
            )
    return GateResult(not problems, problems, len([f for f in gated if f.image not in dev_only]))
