"""Learner access response schema."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.models.learner_access import (
    LearnerAccessStatus,
    LearnerRole,
)


class LearnerAccessResponse(BaseModel):
    """Authorized account relationship with a learner."""

    model_config = ConfigDict(from_attributes=True)

    learner_access_id: UUID
    account_id: UUID
    learner_id: UUID
    role: LearnerRole
    status: LearnerAccessStatus
    created_at: datetime
    updated_at: datetime
