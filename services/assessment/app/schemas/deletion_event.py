"""Identity and Profile deletion request contracts."""

from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict


class DeletionRequestType(StrEnum):
    LEARNER = "LearnerDeletionRequested"
    CONTEXT = "LearningContextDeletionRequested"


class DeletionRequestData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    learner_id: UUID
    context_id: UUID | None = None


class DeletionRequestEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: UUID
    event_type: DeletionRequestType
    schema_version: Literal[1]
    source: Literal["identity-profile"]
    occurred_at: AwareDatetime
    data: DeletionRequestData
