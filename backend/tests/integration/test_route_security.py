"""Generated route-level security suites over the real app's route table (so new routes are covered or fail):

- T-IAM-001: every non-public route answers 401 without a session.
- T-IAM-010: every route declares a catalogued permission, or is listed as self-service (AUTHZ §2.2) or
  public (§2.4). Deny by default.
- T-IAM-005-*: every tenant route, called by a full org admin of org A with org B's id, and with A's id plus
  org B's resource ids, answers 404 and changes nothing in B (FR-IAM-005, ADR-0005).
- T-IAM-006: a low-privilege member gets 404 (not 403) on another tenant's routes.
- T-IAM-008 / T-ORG-005: sensitive actions appear in the org's own audit log, readable only with audit.read.
A route whose path parameter has no cross-tenant fixture, or whose method/path has no sample body, FAILS
the suite (R-8): it must be added here when the route is added. Synthetic data only (I-1).
"""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx
import pytest
from authkit import APPS, add_member, api_settings, create_org, csrf, run, sign_in
from fastapi.routing import APIRoute, iter_route_contexts
from sqlalchemy import Engine, text

from iotnexus.clock import FixedClock
from iotnexus.config import Settings
from iotnexus.orgs.policy import Permission

pytestmark = pytest.mark.integration
Make = Callable[..., httpx.AsyncClient]

PUBLIC = {
    ("POST", "/api/v1/auth/login"),
    ("POST", "/api/v1/auth/password-reset"),
    ("POST", "/api/v1/invitations/preview"),
    ("POST", "/api/v1/invitations/accept"),
}
SELF_SERVICE_PREFIXES = ("/api/v1/auth/",)  # AUTHZ §2.2: act only on the caller's own account
SAMPLE_BODIES: dict[tuple[str, str], Any] = {
    ("PATCH", "/api/v1/orgs/{org_id}"): {"name": "Renamed by attacker"},
    ("PATCH", "/api/v1/orgs/{org_id}/members/{membership_id}"): {"role": "engineer"},
    ("POST", "/api/v1/orgs/{org_id}/invitations"): {
        "email": "attacker-invite@example.test",
        "role": "analyst",
    },
    ("DELETE", "/api/v1/orgs/{org_id}/invitations/{invitation_id}"): None,
    ("POST", "/api/v1/orgs/{org_id}/invitations/{invitation_id}/resend"): None,
}


@pytest.fixture
def settings(test_settings: Settings, migrated: None) -> Settings:
    return api_settings(test_settings)


@dataclass(frozen=True)
class Route:
    path: str  # full path template, prefixes included
    original: APIRoute  # carries the dependency tree


def api_routes() -> list[tuple[str, Route]]:
    """Every /api/v1 route with its full path (FastAPI >= 0.170 nests included routers; iterate contexts)."""
    out = []
    for ctx in iter_route_contexts(APPS[0].routes):
        original, path = ctx.original_route, ctx.path or ""
        if isinstance(original, APIRoute) and path.startswith("/api/v1/"):
            for method in sorted(original.methods - {"HEAD", "OPTIONS"}):
                out.append((method, Route(path, original)))
    assert out, "no API routes found"
    return out


def declared_permissions(route: Route) -> set[str]:
    found: set[str] = set()
    stack = list(route.original.dependant.dependencies)
    while stack:
        dep = stack.pop()
        found |= {str(p) for p in getattr(dep.call, "permissions", ())}
        stack.extend(dep.dependencies)
    return found


def fill(path: str, values: dict[str, str]) -> str:
    for name, value in values.items():
        path = path.replace("{" + name + "}", value)
    assert "{" not in path, f"no fixture for a path parameter in {path}"
    return path


def test_every_route_needs_a_session_and_declares_a_permission(settings: Settings) -> None:
    async def scenario(make: Make, clock: FixedClock) -> None:
        anon = make()
        catalogue = {p.value for p in Permission}
        for method, route in api_routes():
            key = (method, route.path)
            perms = declared_permissions(route)
            if key in PUBLIC:
                assert not perms, key
                continue
            if route.path.startswith(SELF_SERVICE_PREFIXES):
                assert not perms, f"self-service route {key} must not need an org permission"
            else:  # T-IAM-010
                assert perms and perms <= catalogue, f"{key} declares no catalogued permission: {perms}"
            path = fill(
                route.path, {n: str(uuid.uuid4()) for n in ("org_id", "membership_id", "invitation_id")}
            )
            r = await anon.request(method, path, json=SAMPLE_BODIES.get(key) or {})
            assert r.status_code == 401, f"T-IAM-001: {method} {route.path} -> {r.status_code}"

    run(settings, scenario, platform=True)


def test_every_tenant_route_rejects_cross_tenant_access(settings: Settings, owner_engine: Engine) -> None:
    org_a, org_b = create_org(owner_engine, "Tenant A"), create_org(owner_engine, "Tenant B")
    admin_a, analyst_a = (
        add_member(owner_engine, org_a, "org_admin"),
        add_member(owner_engine, org_a, "analyst"),
    )
    add_member(owner_engine, org_b, "org_admin")
    victim = add_member(owner_engine, org_b, "analyst")
    with owner_engine.begin() as c:
        c.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_b)})
        inv_b = c.execute(
            text(
                "INSERT INTO invitations (organization_id, email, role, token_hash, invited_by, expires_at) "
                "VALUES (:o, :e, 'analyst', :h, :u, now() + interval '72 hours') RETURNING id"
            ),
            {
                "o": org_b,
                "e": f"b-{uuid.uuid4().hex[:8]}@example.test",
                "h": uuid.uuid4().bytes * 2,
                "u": victim.user_id,
            },
        ).scalar_one()
    foreign = {"membership_id": str(victim.membership_id), "invitation_id": str(inv_b)}

    async def scenario(make: Make, clock: FixedClock) -> None:
        a, low = make(), make()
        await sign_in(a, admin_a, clock)
        await sign_in(low, analyst_a, clock)
        # Tenant scope only; /platform routes are platform-scoped (403 for non-platform users, WP2.6 tests).
        tenant_routes = [(m, r) for m, r in api_routes() if r.path.startswith("/api/v1/orgs/{org_id}")]
        assert len(tenant_routes) >= 8
        for method, route in tenant_routes:
            key = (method, route.path)
            if method != "GET":
                assert key in SAMPLE_BODIES, f"add a sample body for {key}"
            body = SAMPLE_BODIES.get(key)
            headers = {**csrf(a), "If-Match": '"1"'}
            # 1) org B's id: not found, whatever the caller's role in A
            r = await a.request(
                method, fill(route.path, {"org_id": str(org_b), **foreign}), json=body, headers=headers
            )
            assert r.status_code == 404, f"T-IAM-005 {key} with foreign org -> {r.status_code}"
            r = await low.request(
                method,
                fill(route.path, {"org_id": str(org_b), **foreign}),
                json=body,
                headers={**csrf(low), "If-Match": '"1"'},
            )
            assert r.status_code == 404, f"T-IAM-006 {key} low-privilege foreign -> {r.status_code}"
            # 2) own org, foreign resource ids (IDOR through nested resources)
            if set(foreign) & {p.strip("{}") for p in route.path.split("/") if p.startswith("{")}:
                r = await a.request(
                    method, fill(route.path, {"org_id": str(org_a), **foreign}), json=body, headers=headers
                )
                assert r.status_code == 404, f"T-IAM-005 {key} with foreign resource -> {r.status_code}"

    run(settings, scenario)
    with owner_engine.begin() as c:  # nothing in B changed
        c.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_b)})
        assert (
            c.execute(text("SELECT name FROM organizations WHERE id = :o"), {"o": org_b}).scalar()
            == "Tenant B"
        )
        assert (
            c.execute(
                text("SELECT role FROM memberships WHERE id = :m"), {"m": victim.membership_id}
            ).scalar()
            == "analyst"
        )
        assert (
            c.execute(text("SELECT revoked_at FROM invitations WHERE id = :i"), {"i": inv_b}).scalar() is None
        )
        assert (
            c.execute(
                text("SELECT count(*) FROM invitations WHERE organization_id = :o"), {"o": org_b}
            ).scalar()
            == 1
        )
        assert (
            c.execute(
                text("SELECT count(*) FROM audit_events WHERE organization_id = :o AND actor_id = :u"),
                {"o": org_b, "u": admin_a.user_id},
            ).scalar()
            == 0
        )


def test_sensitive_actions_are_audited_and_readable_only_with_audit_read(
    settings: Settings, owner_engine: Engine
) -> None:
    org, other = create_org(owner_engine), create_org(owner_engine)
    admin, member = add_member(owner_engine, org, "org_admin"), add_member(owner_engine, org, "engineer")
    outsider = add_member(owner_engine, other, "org_admin")

    async def scenario(make: Make, clock: FixedClock) -> None:
        a, e, o = make(), make(), make()
        await sign_in(a, admin, clock)
        await sign_in(e, member, clock)
        await sign_in(o, outsider, clock)
        base = f"/api/v1/orgs/{org}"
        await a.patch(
            f"{base}/members/{member.membership_id}",
            json={"role": "operator"},
            headers={**csrf(a), "If-Match": '"1"'},
        )
        inv = (
            await a.post(
                f"{base}/invitations",
                json={"email": f"x-{uuid.uuid4().hex[:6]}@example.test", "role": "analyst"},
                headers=csrf(a),
            )
        ).json()
        await a.delete(f"{base}/invitations/{inv['id']}", headers=csrf(a))
        await a.patch(base, json={"name": "Audited"}, headers={**csrf(a), "If-Match": '"1"'})
        r = await a.get(f"{base}/audit-events")
        assert r.status_code == 200
        actions = [i["action"] for i in r.json()["items"]]
        for expected in ("member.role_changed", "member.invited", "invitation.revoked", "org.updated"):
            assert expected in actions, expected
        assert all(
            i["action"].split(".")[0] != "auth" for i in r.json()["items"]
        )  # org-less events stay hidden
        page = (await a.get(f"{base}/audit-events", params={"limit": 2})).json()
        assert len(page["items"]) == 2 and page["next_cursor"]
        nxt = (await a.get(f"{base}/audit-events", params={"limit": 2, "cursor": page["next_cursor"]})).json()
        assert {i["id"] for i in nxt["items"]}.isdisjoint({i["id"] for i in page["items"]})
        only = (await a.get(f"{base}/audit-events", params={"action": "org.updated"})).json()["items"]
        assert [i["action"] for i in only] == ["org.updated"]
        assert (await e.get(f"{base}/audit-events")).status_code == 403  # engineer lacks audit.read
        assert (await o.get(f"{base}/audit-events")).status_code == 404  # other tenant
        assert (await a.get(f"{base}/audit-events", params={"cursor": "not-a-cursor"})).status_code == 422

    run(settings, scenario)


def test_the_inventory_flags_an_undeclared_route(settings: Settings) -> None:
    """Meta-test: a tenant route added without `tenant(...)` is caught by the permission check."""

    async def scenario(make: Make, clock: FixedClock) -> None:
        app = APPS[0]

        @app.get("/api/v1/orgs/{org_id}/_undeclared_probe")
        async def probe(org_id: uuid.UUID) -> dict[str, str]:
            return {"leak": str(org_id)}

        found = [r for _, r in api_routes() if r.path.endswith("/_undeclared_probe")]
        assert found and declared_permissions(found[0]) == set()
        assert (
            await make().get(f"/api/v1/orgs/{uuid.uuid4()}/_undeclared_probe")
        ).status_code == 200  # the hole

    run(settings, scenario)
