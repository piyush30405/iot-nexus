"""T-OPS-011: the D-25 vulnerability gate blocks unreviewed CVEs locally and unaccepted ones off-machine."""

from datetime import date
from typing import Any

from iotnexus.ops.vuln_gate import Finding, evaluate, parse_sarif

TODAY = date(2026, 12, 30)


def finding(image: str = "mosquitto", cve: str = "CVE-1", severity: str = "HIGH") -> Finding:
    return Finding(image, cve, severity, "pkg:apk/alpine/openssl@3.5.9-r0", "3.5.10-r0")


def doc(expires: str = "2027-03-31", **entry: Any) -> dict[str, Any]:
    return {
        "expires": expires,
        "dev_only_images": ["mailpit"],
        "exceptions": [{"image": "mosquitto", "cve": "CVE-1", **entry}],
    }


def test_local_passes_when_every_finding_was_reviewed() -> None:
    assert evaluate([finding()], doc(), "local", TODAY).passed


def test_local_fails_on_new_unreviewed_cve() -> None:
    result = evaluate([finding(), finding(cve="CVE-NEW")], doc(), "local", TODAY)
    assert not result.passed
    assert any("CVE-NEW" in p for p in result.problems)


def test_local_fails_when_review_expired() -> None:
    assert not evaluate([finding()], doc(expires="2026-12-01"), "local", TODAY).passed


DEPLOYED = frozenset({"mosquitto", "backend"})


def test_nonlocal_blocks_on_any_critical_or_high_without_explicit_acceptance() -> None:
    result = evaluate([finding()], doc(), "nonlocal", TODAY, DEPLOYED)  # a local-only exception is not enough
    assert not result.passed
    assert "blocks deployment" in result.problems[0]


def test_nonlocal_passes_with_unexpired_explicit_acceptance_and_fails_when_expired() -> None:
    accepted = doc(nonlocal_acceptance={"decision": "D-99", "expires": "2027-01-31"})
    assert evaluate([finding()], accepted, "nonlocal", TODAY, DEPLOYED).passed
    assert not evaluate([finding()], accepted, "nonlocal", date(2027, 2, 1), DEPLOYED).passed


def test_nonlocal_ignores_low_severities_and_images_not_being_deployed() -> None:
    findings = [finding(image="timescaledb", cve="CVE-X"), finding(cve="CVE-LOW", severity="MEDIUM")]
    result = evaluate(findings, doc(), "nonlocal", TODAY, DEPLOYED)
    assert result.passed
    assert result.gated_findings == 0


def test_nonlocal_fails_when_a_dev_only_image_is_deployed_even_without_findings() -> None:
    result = evaluate([], doc(), "nonlocal", TODAY, frozenset({"backend", "mailpit"}))
    assert not result.passed
    assert result.problems == ["dev-only image mailpit must not be part of a non-local deployment"]


def test_nonlocal_fails_without_an_explicit_list_of_deployed_images() -> None:
    result = evaluate([], doc(), "nonlocal", TODAY)
    assert not result.passed
    assert "exact list of images" in result.problems[0]


def test_parse_sarif_extracts_cve_package_and_fix() -> None:
    sarif = {
        "runs": [
            {
                "tool": {
                    "driver": {
                        "rules": [
                            {
                                "id": "CVE-2026-1",
                                "properties": {"cvssV3_severity": "CRITICAL", "fixed_version": "1.2"},
                            }
                        ]
                    }
                },
                "results": [
                    {"ruleId": "CVE-2026-1", "message": {"text": "Package          :pkg:deb/x@1.0  \n"}}
                ],
            }
        ]
    }
    assert parse_sarif("backend", sarif) == [
        Finding("backend", "CVE-2026-1", "CRITICAL", "pkg:deb/x@1.0", "1.2")
    ]
