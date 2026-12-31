"""Org and member API schemas (API_SPEC §3 "Organisation and members")."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Role = Literal["org_admin", "engineer", "operator", "analyst"]


class OrgView(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    status: str
    version: int


class OrgUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=100)


class MemberView(BaseModel):
    membership_id: uuid.UUID
    user_id: uuid.UUID
    email: str
    display_name: str
    role: str
    status: str
    created_at: datetime
    version: int


class MemberPage(BaseModel):
    items: list[MemberView]
    next_cursor: str | None


class MemberUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Role | None = None
    status: Literal["active", "deactivated"] | None = None
