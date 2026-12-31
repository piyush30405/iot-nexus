"""T-IAM-017 (C-14.3/14.4): `orgs/policy.py` equals the AUTHZ_MODEL catalogue, and no code outside the policy
module compares role names. Also checks the escalation helpers work on permission sets (§4.2)."""

import ast
import re
from pathlib import Path

from iotnexus.orgs.policy import (
    PLATFORM_PERMISSIONS,
    ROLES,
    Permission,
    can_grant,
    permissions_for,
    requires_mfa,
)

ROOT = Path(__file__).resolve().parents[3]
SRC = ROOT / "backend" / "src" / "iotnexus"
AUTHZ = (ROOT / "docs" / "AUTHZ_MODEL.md").read_text(encoding="utf-8")
COLUMNS = ("org_admin", "engineer", "operator", "analyst")


def catalogue() -> dict[str, set[str]]:
    section = AUTHZ.split("### 2.1 Permission catalogue", 1)[1].split("### 2.2", 1)[0]
    grants: dict[str, set[str]] = {role: set() for role in COLUMNS}
    for line in section.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        match = re.fullmatch(r"`([a-z_.]+)`", cells[0]) if cells else None
        if not match or len(cells) < 5:
            continue
        for role, cell in zip(COLUMNS, cells[1:5], strict=True):
            if cell == "✅":
                grants[role].add(match.group(1))
            else:
                assert cell == "—", f"unexpected cell {cell!r} for {match.group(1)}"
    return grants


def test_role_permission_map_equals_the_documented_catalogue() -> None:
    documented = catalogue()
    assert set(ROLES) == set(COLUMNS)
    for role in COLUMNS:
        assert {p.value for p in permissions_for(role)} == documented[role], role
    totals = re.search(r"Totals: org_admin (\d+), engineer (\d+), operator (\d+), analyst (\d+)", AUTHZ)
    assert totals and [len(documented[r]) for r in COLUMNS] == [int(n) for n in totals.groups()]


def test_platform_permissions_match_section_3_and_no_role_grants_them() -> None:
    section = AUTHZ.split("## 3. Platform scope", 1)[1].split("## 4.", 1)[0]
    documented = set(re.findall(r"^\| `(platform\.[a-z_.]+)`", section, re.M))
    assert documented == {p.value for p in PLATFORM_PERMISSIONS}
    for role in ROLES:
        assert not permissions_for(role) & PLATFORM_PERMISSIONS  # AUTHZ §4.3
    assert permissions_for("nonexistent") == frozenset()  # deny by default


def test_escalation_and_mfa_rules_are_expressed_on_permission_sets() -> None:
    admin, engineer = permissions_for("org_admin"), permissions_for("engineer")
    assert can_grant(admin, "engineer") and can_grant(engineer, "operator")
    assert not can_grant(engineer, "org_admin") and not can_grant(admin, "platform_admin")
    custom = frozenset({Permission.MEMBER_UPDATE_ROLE, Permission.ORG_READ})  # future custom role
    assert not can_grant(custom, "analyst")  # analyst has permissions the custom set lacks
    assert requires_mfa(True, []) and requires_mfa(False, ["engineer", "org_admin"])
    assert not requires_mfa(False, ["engineer", "operator", "analyst"])


def _role_comparisons(tree: ast.AST) -> list[int]:
    """Equality/membership comparisons that involve a role-name literal or a `.role` attribute."""
    lines = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Compare):
            continue
        if not any(isinstance(op, ast.Eq | ast.NotEq | ast.In | ast.NotIn) for op in node.ops):
            continue
        operands = [node.left, *node.comparators]
        role_attr = any(isinstance(o, ast.Attribute) and o.attr == "role" for o in operands)
        literal_role = any(
            isinstance(n, ast.Constant) and n.value in COLUMNS for o in operands for n in ast.walk(o)
        )
        if role_attr or literal_role:
            lines.append(node.lineno)
    return lines


def test_no_role_name_comparisons_outside_the_policy_module() -> None:
    offenders = {}
    for path in SRC.rglob("*.py"):
        if path == SRC / "orgs" / "policy.py":
            continue
        found = _role_comparisons(ast.parse(path.read_text(encoding="utf-8")))
        if found:
            offenders[str(path.relative_to(SRC))] = found
    assert offenders == {}


def test_the_lint_itself_catches_role_comparisons() -> None:
    for snippet in ("m.role == other", "x = r in ('org_admin',)", "if 'engineer' != y: pass"):
        assert _role_comparisons(ast.parse(snippet)), snippet
    assert not _role_comparisons(ast.parse("role is not None and process_role == 'api'"))
