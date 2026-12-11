"""Learning context API request and response schemas."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.learning_context import (
    LearningContextStatus,
    LearningContextType,
)


class LearningContextCreate(BaseModel):
    """Request to create a learning context."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    display_name: str = Field(min_length=1, max_length=120)
    context_type: LearningContextType
    provider_name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=2000)


class LearningContextResponse(BaseModel):
    """Public representation of a learning context."""

    model_config = ConfigDict(from_attributes=True)

    context_id: UUID
    learner_id: UUID
    display_name: str
    context_type: LearningContextType
    provider_name: str | None
    description: str | None
    status: LearningContextStatus
    created_at: datetime
    updated_at: datetime
