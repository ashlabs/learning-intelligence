"""Versioned Learner Intelligence domain event contracts."""

from datetime import datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class EventType(StrEnum):
    LEARNER_SKILL_STATE_UPDATED = "LearnerSkillStateUpdated"
    LEARNER_DATA_DELETION_COMPLETED = "LearnerDataDeletionCompleted"
    LEARNING_CONTEXT_DATA_DELETION_COMPLETED = "LearningContextDataDeletionCompleted"


class LearnerSkillStateEventData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    learner_id: UUID
    state_id: UUID
    skill_id: UUID
    skill_code: str
    revision: int = Field(ge=1)


class LearnerDeletionCompletedData(BaseModel):
    model_config = ConfigDict(extra="forbid")

    learner_id: UUID
    request_event_id: UUID


class LearningContextDeletionCompletedData(LearnerDeletionCompletedData):
    context_id: UUID


EVENT_DATA_SCHEMAS: dict[EventType, type[BaseModel]] = {
    EventType.LEARNER_SKILL_STATE_UPDATED: LearnerSkillStateEventData,
    EventType.LEARNER_DATA_DELETION_COMPLETED: (LearnerDeletionCompletedData),
    EventType.LEARNING_CONTEXT_DATA_DELETION_COMPLETED: (LearningContextDeletionCompletedData),
}


class DomainEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: UUID
    event_type: EventType
    schema_version: Literal[1] = 1
    source: Literal["learner-intelligence"] = "learner-intelligence"
    occurred_at: datetime
    data: dict
