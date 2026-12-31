"""Compose image references must match infra/versions.lock (C-4.1, drift guard for T-OPS-007)."""

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]


def lock() -> dict[str, str]:
    lines = (REPO / "infra" / "versions.lock").read_text(encoding="utf-8").splitlines()
    return dict(line.split("=", 1) for line in lines if line and not line.startswith("#"))


def test_compose_images_are_the_pinned_digests() -> None:
    compose = (REPO / "infra" / "compose.yaml").read_text(encoding="utf-8")
    images = set(re.findall(r"^\s*image:\s*(\S+@sha256:[0-9a-f]{64})", compose, re.M))
    pinned = {lock()[k] for k in ("postgres_image", "mosquitto_image", "mailpit_image")}
    assert images == pinned


def test_every_third_party_image_is_digest_pinned() -> None:
    compose = (REPO / "infra" / "compose.yaml").read_text(encoding="utf-8")
    refs = re.findall(r"^\s*image:\s*(\S+)", compose, re.M)
    unpinned = [r for r in refs if "@sha256:" not in r and not r.startswith("iotnexus-")]
    assert unpinned == []


def test_every_published_port_binds_to_localhost_only() -> None:
    """T-OPS-010 (D-25): no service may be published on a non-loopback interface."""
    published: list[str] = []
    in_block = False
    for line in (REPO / "infra" / "compose.yaml").read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped.startswith("ports:"):
            published += re.findall(r'"([^"]+)"', stripped)
            in_block = stripped == "ports:"
        elif in_block and stripped.startswith("- "):
            published += re.findall(r'"([^"]+)"', stripped)
        else:
            in_block = False
    assert len(published) >= 5  # guards against the parser silently finding nothing
    assert [p for p in published if not p.startswith("127.0.0.1:")] == []


def test_dockerfile_base_image_is_digest_pinned() -> None:
    dockerfile = (REPO / "backend" / "Dockerfile").read_text(encoding="utf-8")
    assert all("@sha256:" in line for line in dockerfile.splitlines() if line.startswith("FROM "))
