"""Auth API schemas (API_SPEC §3 "Auth and self"). Inputs are bounded; outputs never carry secrets."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

EMAIL_PATTERN = r"^[^@\s]{1,64}@[^@\s]{1,189}$"


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=254, pattern=EMAIL_PATTERN)
    password: str = Field(min_length=1, max_length=256)


class ReauthRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: str = Field(min_length=1, max_length=256)
    totp_code: str | None = Field(default=None, pattern=r"^[0-9]{6}$")


class PasswordChangeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    new_password: str = Field(min_length=1, max_length=256)


class UserView(BaseModel):
    id: uuid.UUID
    email: str
    display_name: str
    is_platform_admin: bool


class MembershipView(BaseModel):
    organization_id: uuid.UUID
    organization_name: str
    organization_status: str
    role: str
    permissions: list[str]


class MfaView(BaseModel):
    required: bool
    enrolled: bool
    verified: bool


class SessionView(BaseModel):
    user: UserView
    memberships: list[MembershipView]
    mfa: MfaView
    csrf_token: str
    idle_expires_at: datetime
    absolute_expires_at: datetime
    reauth_valid_until: datetime | None


class PasswordResetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")
    new_password: str = Field(min_length=1, max_length=256)
