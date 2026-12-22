"""Assessment domain event contracts."""

from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict


class EventType(StrEnum):
    LEARNER_DATA_DELETION_COMPLETED = "AssessmentLearnerDataDeletionCompleted"
    LEARNING_CONTEXT_DATA_DELETION_COMPLETED = "AssessmentLearningContextDataDeletionCompleted"


class LearnerDeletionCompletedData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    learner_id: UUID
    request_event_id: UUID


class ContextDeletionCompletedData(LearnerDeletionCompletedData):
    context_id: UUID


EVENT_DATA_SCHEMAS: dict[EventType, type[BaseModel]] = {
    EventType.LEARNER_DATA_DELETION_COMPLETED: LearnerDeletionCompletedData,
    EventType.LEARNING_CONTEXT_DATA_DELETION_COMPLETED: ContextDeletionCompletedData,
}


class DomainEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: UUID
    event_type: EventType
    schema_version: Literal[1] = 1
    source: Literal["assessment"] = "assessment"
    occurred_at: AwareDatetime
    data: dict
