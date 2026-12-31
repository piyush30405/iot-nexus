"""Authorisation policy: the ONLY place where role names appear (ADR-0014 C-14.4, AUTHZ_MODEL §2-§4).

`permissions_for(role)` is the single role-dependent function; a future roles table replaces it.
Everything else works on permission sets. T-IAM-017 checks this map against AUTHZ_MODEL §2.1 and §3.
"""

from collections.abc import Iterable
from enum import StrEnum


class Permission(StrEnum):
    # Organisation scope (AUTHZ_MODEL §2.1). Values are stable strings: never renamed, only deprecated.
    ORG_READ = "org.read"
    ORG_UPDATE = "org.update"
    MEMBER_READ = "member.read"
    MEMBER_INVITE = "member.invite"
    INVITATION_REVOKE = "invitation.revoke"
    MEMBER_UPDATE_ROLE = "member.update_role"
    MEMBER_DEACTIVATE = "member.deactivate"
    DEVICE_READ = "device.read"
    DEVICE_CREATE = "device.create"
    DEVICE_UPDATE = "device.update"
    DEVICE_LIFECYCLE = "device.lifecycle"
    DEVICE_CREDENTIAL_ISSUE = "device.credential.issue"
    TELEMETRY_READ = "telemetry.read"
    TELEMETRY_EXPORT = "telemetry.export"
    QUARANTINE_READ = "quarantine.read"
    RULE_READ = "rule.read"
    RULE_WRITE = "rule.write"
    INCIDENT_READ = "incident.read"
    INCIDENT_ACKNOWLEDGE = "incident.acknowledge"
    INCIDENT_RESOLVE = "incident.resolve"
    NOTIFICATION_RESEND = "notification.resend"
    CHANNEL_READ = "channel.read"
    CHANNEL_WRITE = "channel.write"
    AUDIT_READ = "audit.read"
    # Platform scope (AUTHZ_MODEL §3): only via is_platform_admin, never via a role (§4.3).
    PLATFORM_ORG_LIST = "platform.org.list"
    PLATFORM_ORG_CREATE = "platform.org.create"
    PLATFORM_ORG_SUSPEND = "platform.org.suspend"
    PLATFORM_ORG_INVITE_ADMIN = "platform.org.invite_admin"
    PLATFORM_HEALTH_READ = "platform.health.read"
    PLATFORM_OUTBOX_REQUEUE_DEAD = "platform.outbox.requeue_dead"


P = Permission
_ANALYST = frozenset(
    {
        P.ORG_READ,
        P.MEMBER_READ,
        P.DEVICE_READ,
        P.TELEMETRY_READ,
        P.TELEMETRY_EXPORT,
        P.RULE_READ,
        P.INCIDENT_READ,
    }
)
_OPERATOR = frozenset(
    {
        P.ORG_READ,
        P.MEMBER_READ,
        P.DEVICE_READ,
        P.TELEMETRY_READ,
        P.RULE_READ,
        P.INCIDENT_READ,
        P.INCIDENT_ACKNOWLEDGE,
        P.INCIDENT_RESOLVE,
        P.NOTIFICATION_RESEND,
        P.CHANNEL_READ,
    }
)
_ENGINEER = frozenset(
    _OPERATOR
    | {
        P.DEVICE_CREATE,
        P.DEVICE_UPDATE,
        P.DEVICE_LIFECYCLE,
        P.DEVICE_CREDENTIAL_ISSUE,
        P.TELEMETRY_EXPORT,
        P.QUARANTINE_READ,
        P.RULE_WRITE,
    }
)
ORG_PERMISSIONS = frozenset(p for p in Permission if not p.value.startswith("platform."))
PLATFORM_PERMISSIONS = frozenset(p for p in Permission if p.value.startswith("platform."))
_ROLE_PERMISSIONS: dict[str, frozenset[Permission]] = {
    "org_admin": ORG_PERMISSIONS,
    "engineer": _ENGINEER,
    "operator": _OPERATOR,
    "analyst": _ANALYST,
}
ROLES = tuple(_ROLE_PERMISSIONS)
# The permission that makes a membership an "administrator" for MFA (C-6.1) and last-admin (§4.4) rules.
ADMIN_PERMISSION = P.MEMBER_UPDATE_ROLE


def permissions_for(role: str) -> frozenset[Permission]:
    """Unknown roles get nothing (deny by default)."""
    return _ROLE_PERMISSIONS.get(role, frozenset())


def is_admin_permission_set(permissions: frozenset[Permission]) -> bool:
    return ADMIN_PERMISSION in permissions


def requires_mfa(is_platform_admin: bool, roles: Iterable[str]) -> bool:
    """C-6.1 / AUTHZ §2.3: platform admins and anyone holding org-admin permissions in any org."""
    return is_platform_admin or any(is_admin_permission_set(permissions_for(r)) for r in roles)


def can_grant(granter: frozenset[Permission], role: str) -> bool:
    """AUTHZ §4.2: nobody can assign a role whose permission set exceeds their own."""
    return role in _ROLE_PERMISSIONS and permissions_for(role) <= granter


def is_known_role(role: str) -> bool:
    return role in _ROLE_PERMISSIONS


def same_role(a: str, b: str) -> bool:
    return a == b
