"""Invitation API schemas. Tokens are accepted in request bodies only and never returned (P2-11)."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from iotnexus.identity.schemas import EMAIL_PATTERN
from iotnexus.orgs.schemas import Role

TOKEN_PATTERN = r"^[A-Za-z0-9_-]{43}$"  # noqa: S105 - a format pattern, not a credential


class InvitationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=254, pattern=EMAIL_PATTERN)
    role: Role


class InvitationView(BaseModel):
    id: uuid.UUID
    email: str
    role: str
    invited_by: uuid.UUID
    created_at: datetime
    expires_at: datetime
    accepted_at: datetime | None
    revoked_at: datetime | None
    delivery_status: str


class TokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(pattern=TOKEN_PATTERN)


class AcceptRequest(TokenRequest):
    display_name: str | None = Field(default=None, min_length=1, max_length=100)
    password: str | None = Field(default=None, min_length=1, max_length=256)


class PreviewView(BaseModel):
    organization_name: str
    role: str
    account_exists: bool


class AcceptedView(BaseModel):
    organization_id: uuid.UUID
    signed_in: bool
    enrollment_token: str | None
