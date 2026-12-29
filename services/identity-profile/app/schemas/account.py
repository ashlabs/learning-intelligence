"""Account API response schemas."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.models.account import AccountStatus


class AccountResponse(BaseModel):
    """Public representation of an internal account."""

    model_config = ConfigDict(from_attributes=True)

    account_id: UUID
    status: AccountStatus
    created_at: datetime
    updated_at: datetime


class AccountPersonaResponse(BaseModel):
    """A personal or institution-scoped account persona."""

    role: Literal["student", "parent", "teacher", "administrator"]
    school_id: UUID | None = None
    school_name: str | None = None
