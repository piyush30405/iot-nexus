"""T-ORG-003 invitation lifecycle (expired / reused / revoked / wrong account), T-ORG-004 (operator cannot
invite, grant subset), D-29 (invitation as MFA enrolment proof), A-1 (delivery status, re-send issues a new
token), P2-11 (token never in responses or logs), cross-tenant revocation. Synthetic data only (I-1)."""

import base64
import uuid
from collections.abc import Callable
from datetime import timedelta

import httpx
import pytest
import structlog.testing
from authkit import CapturingMailer, add_member, api_settings, create_org, csrf, run, sign_in
from sqlalchemy import Engine

from iotnexus.clock import FixedClock
from iotnexus.config import Settings
from iotnexus.identity import totp

pytestmark = pytest.mark.integration
Make = Callable[..., httpx.AsyncClient]
STRONG = "an invited user's passphrase"


@pytest.fixture
def settings(test_settings: Settings, migrated: None) -> Settings:
    return api_settings(test_settings)


def email() -> str:
    return f"invitee-{uuid.uuid4().hex[:10]}@example.test"


async def invite(c: httpx.AsyncClient, org: uuid.UUID, address: str, role: str = "analyst") -> httpx.Response:
    return await c.post(
        f"/api/v1/orgs/{org}/invitations", json={"email": address, "role": role}, headers=csrf(c)
    )


def test_new_user_accepts_once_and_the_token_never_leaks(settings: Settings, owner_engine: Engine) -> None:
    org = create_org(owner_engine, "Invite Co")
    admin = add_member(owner_engine, org, "org_admin")
    mailer = CapturingMailer()
    address = email()

    async def scenario(make: Make, clock: FixedClock) -> None:
        a = make()
        await sign_in(a, admin, clock)
        r = await invite(a, org, address)
        assert r.status_code == 201 and r.json()["delivery_status"] == "sent"
        token = mailer.token_in_last()
        assert token not in r.text
        listed = await a.get(f"/api/v1/orgs/{org}/invitations")
        assert listed.status_code == 200 and token not in listed.text and "token" not in listed.text
        assert (await invite(a, org, address)).status_code == 409  # one open invitation per e-mail

        anon = make()
        r = await anon.post("/api/v1/invitations/preview", json={"token": token})
        assert r.json() == {"organization_name": "Invite Co", "role": "analyst", "account_exists": False}
        r = await anon.post("/api/v1/invitations/preview", json={"token": "A" * 43})
        assert r.status_code == 404
        r = await anon.post(
            "/api/v1/invitations/accept", json={"token": token, "display_name": "New", "password": "short"}
        )
        assert r.status_code == 422
        r = await anon.post(
            "/api/v1/invitations/accept", json={"token": token, "display_name": "New", "password": STRONG}
        )
        assert r.status_code == 200 and r.json()["signed_in"] is True and r.json()["enrollment_token"] is None
        session = (await anon.get("/api/v1/auth/session")).json()
        assert session["memberships"][0]["organization_id"] == str(org)
        assert (await anon.get(f"/api/v1/orgs/{org}")).status_code == 200
        again = make()
        r = await again.post(
            "/api/v1/invitations/accept", json={"token": token, "display_name": "X", "password": STRONG}
        )
        assert r.status_code == 404  # single use
        assert (await invite(a, org, address)).status_code == 409  # now a member

    with structlog.testing.capture_logs() as logs:
        run(settings, scenario, mailer=mailer)
    assert mailer.token_in_last() not in repr(logs)


def test_revoke_resend_and_expiry(settings: Settings, owner_engine: Engine) -> None:
    org = create_org(owner_engine)
    admin = add_member(owner_engine, org, "org_admin")
    mailer = CapturingMailer()

    async def scenario(make: Make, clock: FixedClock) -> None:
        a, anon = make(), make()
        await sign_in(a, admin, clock)
        inv = (await invite(a, org, email())).json()
        first = mailer.token_in_last()
        r = await a.post(f"/api/v1/orgs/{org}/invitations/{inv['id']}/resend", headers=csrf(a))
        assert r.status_code == 200
        second = mailer.token_in_last()
        assert second != first
        assert (await anon.post("/api/v1/invitations/preview", json={"token": first})).status_code == 404
        assert (await anon.post("/api/v1/invitations/preview", json={"token": second})).status_code == 200
        assert (
            await a.delete(f"/api/v1/orgs/{org}/invitations/{inv['id']}", headers=csrf(a))
        ).status_code == 204
        assert (await anon.post("/api/v1/invitations/preview", json={"token": second})).status_code == 404
        assert (
            await a.delete(f"/api/v1/orgs/{org}/invitations/{inv['id']}", headers=csrf(a))
        ).status_code == 404

        await invite(a, org, email())
        late = mailer.token_in_last()
        clock.advance(timedelta(hours=73))
        assert (await make().post("/api/v1/invitations/preview", json={"token": late})).status_code == 404

    run(settings, scenario, mailer=mailer)


def test_existing_accounts_must_be_signed_in_as_the_invited_user(
    settings: Settings, owner_engine: Engine
) -> None:
    org, other_org = create_org(owner_engine), create_org(owner_engine)
    admin = add_member(owner_engine, org, "org_admin")
    invited = add_member(owner_engine, other_org, "analyst")  # already has an account elsewhere
    stranger = add_member(owner_engine, other_org, "analyst")
    mailer = CapturingMailer()

    async def scenario(make: Make, clock: FixedClock) -> None:
        a = make()
        await sign_in(a, admin, clock)
        await invite(a, org, invited.email, "engineer")
        token = mailer.token_in_last()
        anon = make()
        assert (await anon.post("/api/v1/invitations/preview", json={"token": token})).json()[
            "account_exists"
        ]
        r = await anon.post("/api/v1/invitations/accept", json={"token": token})
        assert r.status_code == 401  # the token alone never attaches a membership to an existing account
        s = make()
        await sign_in(s, stranger, clock)
        r = await s.post("/api/v1/invitations/accept", json={"token": token}, headers=csrf(s))
        assert r.status_code == 403
        i = make()
        await sign_in(i, invited, clock)
        r = await i.post("/api/v1/invitations/accept", json={"token": token}, headers=csrf(i))
        assert r.status_code == 200
        orgs = {m["organization_id"] for m in (await i.get("/api/v1/auth/session")).json()["memberships"]}
        assert orgs == {str(org), str(other_org)}

    run(settings, scenario, mailer=mailer)


def test_only_permitted_roles_invite_and_cross_tenant_ids_are_not_found(
    settings: Settings, owner_engine: Engine
) -> None:
    org, foreign = create_org(owner_engine), create_org(owner_engine)
    admin, operator = add_member(owner_engine, org, "org_admin"), add_member(owner_engine, org, "operator")
    foreign_admin = add_member(owner_engine, foreign, "org_admin")
    mailer = CapturingMailer()

    async def scenario(make: Make, clock: FixedClock) -> None:
        o, a, f = make(), make(), make()
        await sign_in(o, operator, clock)
        await sign_in(a, admin, clock)
        await sign_in(f, foreign_admin, clock)
        assert (await invite(o, org, email())).status_code == 403  # T-ORG-004: operator cannot invite
        assert (await o.get(f"/api/v1/orgs/{org}/invitations")).status_code == 403
        foreign_inv = (await invite(f, foreign, email())).json()
        r = await a.delete(f"/api/v1/orgs/{org}/invitations/{foreign_inv['id']}", headers=csrf(a))
        assert r.status_code == 404  # another tenant's invitation is invisible
        r = await a.post(
            f"/api/v1/orgs/{foreign}/invitations", json={"email": email(), "role": "analyst"}, headers=csrf(a)
        )
        assert r.status_code == 404

    run(settings, scenario, mailer=mailer)


def test_admin_invitation_requires_mfa_enrolment_with_the_returned_proof(
    settings: Settings, owner_engine: Engine
) -> None:
    org = create_org(owner_engine)
    admin = add_member(owner_engine, org, "org_admin")
    mailer = CapturingMailer()

    async def scenario(make: Make, clock: FixedClock) -> None:
        a = make()
        await sign_in(a, admin, clock)
        await invite(a, org, email(), "org_admin")
        token = mailer.token_in_last()
        n = make()
        r = await n.post(
            "/api/v1/invitations/accept",
            json={"token": token, "display_name": "New Admin", "password": STRONG},
        )
        proof = r.json()["enrollment_token"]
        assert r.status_code == 200 and proof
        r = await n.get(f"/api/v1/orgs/{org}")
        assert r.status_code == 403 and r.json()["error"]["code"] == "mfa_enrollment_required"  # P2-1
        r = await n.post("/api/v1/auth/mfa/totp/enroll", json={"enrollment_token": proof}, headers=csrf(n))
        secret = r.json()["secret"]
        seed = base64.b32decode(secret + "=" * (-len(secret) % 8))
        r = await n.post(
            "/api/v1/auth/mfa/totp/confirm",
            json={"code": totp.hotp(seed, totp.step_of(clock.now())), "enrollment_token": proof},
            headers=csrf(n),
        )
        assert r.status_code == 200
        assert (await n.get(f"/api/v1/orgs/{org}")).status_code == 200

    run(settings, scenario, mailer=mailer)


def test_failed_delivery_is_recorded(settings: Settings, owner_engine: Engine) -> None:
    org = create_org(owner_engine)
    admin = add_member(owner_engine, org, "org_admin")

    async def scenario(make: Make, clock: FixedClock) -> None:
        a = make()
        await sign_in(a, admin, clock)
        r = await invite(a, org, email())
        assert r.status_code == 201 and r.json()["delivery_status"] == "failed"

    run(settings, scenario, mailer=CapturingMailer(fail=True))


def test_smtp_mailer_delivers_to_the_local_mailpit_sink(test_settings: Settings) -> None:
    """A-1 with the real SMTP client against Mailpit (local sink, no real delivery)."""
    import asyncio

    from authkit import read_ports

    from iotnexus.mail import SmtpMailer

    smtp_port, api_port = read_ports()
    address = email()
    mailer = SmtpMailer("127.0.0.1", smtp_port, "IoT Nexus <no-reply@iotnexus.local>", 5.0)
    assert asyncio.run(mailer.send(address, "Subject", "Body", template="test"))
    found = httpx.get(
        f"http://127.0.0.1:{api_port}/api/v1/search", params={"query": f"to:{address}"}, timeout=5
    )
    assert found.status_code == 200 and found.json()["messages_count"] == 1
    assert not asyncio.run(
        SmtpMailer("127.0.0.1", 1, "x@example.test", 1.0).send(address, "s", "b", template="t")
    )
