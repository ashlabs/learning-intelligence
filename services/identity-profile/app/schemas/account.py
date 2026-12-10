"""Account API response schemas."""

from datetime import datetime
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
