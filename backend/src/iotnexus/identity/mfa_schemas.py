"""MFA API schemas (PHASE_2_PLAN §5.3). Secrets appear only in one-time enrolment/regeneration responses."""

from pydantic import BaseModel, ConfigDict, Field

ENROLLMENT_TOKEN = r"^[A-Za-z0-9_-]{43}$"  # noqa: S105 - a format pattern, not a credential


class MfaStatusView(BaseModel):
    required: bool
    enrolled: bool
    verified: bool
    pending: bool
    recovery_codes_remaining: int


class EnrollStartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enrollment_token: str | None = Field(default=None, pattern=ENROLLMENT_TOKEN)


class EnrollStartView(BaseModel):
    secret: str
    otpauth_uri: str
    qr_svg: str


class EnrollConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(pattern=r"^[0-9]{6}$")
    enrollment_token: str | None = Field(default=None, pattern=ENROLLMENT_TOKEN)


class RecoveryCodesView(BaseModel):
    recovery_codes: list[str]


class VerifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str | None = Field(default=None, pattern=r"^[0-9]{6}$")
    recovery_code: str | None = Field(default=None, min_length=16, max_length=24)
