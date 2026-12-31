"""Typed domain errors, mapped centrally to the API error envelope (ENGINEERING_STANDARDS §2, API_SPEC §2).

Messages are fixed, human-readable texts: they never include input values, identifiers of other tenants,
secrets or internal details.
"""

from typing import ClassVar


class DomainError(Exception):
    status: ClassVar[int] = 400
    code: ClassVar[str] = "bad_request"
    message: ClassVar[str] = "The request is invalid."

    def __init__(
        self,
        message: str | None = None,
        *,
        retry_after_s: int | None = None,
        details: list[tuple[str, str]] | None = None,
    ) -> None:
        self.text = message or self.message
        self.retry_after_s = retry_after_s
        self.details = details or []  # (field, issue) pairs: fixed codes, never input values
        super().__init__(self.text)


class NotAuthenticated(DomainError):
    status, code, message = 401, "not_authenticated", "Authentication is required."


class SessionExpired(DomainError):
    status, code, message = 401, "session_expired", "Your session has expired. Please sign in again."


class InvalidCredentials(DomainError):
    # One message for unknown e-mail, wrong password and deactivated account (no enumeration, FR-IAM-009).
    status, code, message = 401, "invalid_credentials", "Invalid e-mail or password."


class PermissionDenied(DomainError):
    status, code, message = 403, "permission_denied", "You do not have permission for this action."


class MfaRequired(DomainError):
    status, code, message = 403, "mfa_required", "Multi-factor verification is required."


class MfaEnrollmentRequired(DomainError):
    status, code, message = 403, "mfa_enrollment_required", "Multi-factor enrolment is required."


class ReauthRequired(DomainError):
    status, code, message = 403, "reauth_required", "Please confirm your identity to continue."


class OrgSuspended(DomainError):
    status, code, message = 403, "org_suspended", "This organisation is suspended."


class CsrfFailed(DomainError):
    status, code, message = 403, "csrf_failed", "The request could not be verified."


class OriginNotAllowed(DomainError):
    status, code, message = 403, "origin_not_allowed", "The request origin is not allowed."


class NotFound(DomainError):
    # Also used for other tenants' resources (FR-IAM-006).
    status, code, message = 404, "resource_not_found", "Resource not found."


class Conflict(DomainError):
    status, code, message = 409, "conflict", "The request conflicts with the current state."


class LastAdmin(DomainError):
    status, code, message = 409, "last_admin", "An organisation needs at least one administrator."


class InvalidStateTransition(DomainError):
    status, code, message = (
        409,
        "invalid_state_transition",
        "This change is not allowed in the current state.",
    )


class VersionMismatch(DomainError):
    status, code, message = 412, "version_mismatch", "The resource was changed by someone else."


class ValidationFailed(DomainError):
    status, code, message = 422, "validation_failed", "The request failed validation."


class RateLimited(DomainError):
    status, code, message = 429, "rate_limited", "Too many requests."


class LoginLocked(DomainError):
    status, code, message = 429, "login_locked", "Too many attempts. Try again later."


class DependencyUnavailable(DomainError):
    # Fail closed: e.g. the shared throttle store is unreachable (ADR-0015 C-15.1).
    status, code, message = 503, "dependency_unavailable", "A required service is unavailable."
