"""Versioned Identity and Profile domain event contracts."""

from datetime import datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class EventType(StrEnum):
    """Supported domain event types."""

    LEARNER_CREATED = "LearnerCreated"
    LEARNER_ARCHIVED = "LearnerArchived"
    LEARNER_RESTORED = "LearnerRestored"
    LEARNER_ACCESS_REVOKED = "LearnerAccessRevoked"
    LEARNING_CONTEXT_ARCHIVED = "LearningContextArchived"
    LEARNING_CONTEXT_RESTORED = "LearningContextRestored"
    LEARNING_PREFERENCES_UPDATED = "LearningPreferencesUpdated"
    LEARNER_DELETION_REQUESTED = "LearnerDeletionRequested"
    LEARNING_CONTEXT_DELETION_REQUESTED = "LearningContextDeletionRequested"


class LearnerEventData(BaseModel):
    """Learner-specific event data."""

    model_config = ConfigDict(extra="forbid")

    learner_id: UUID


class LearnerAccessEventData(LearnerEventData):
    """Learner access relationship event data."""

    account_id: UUID
    learner_access_id: UUID


class LearningContextEventData(LearnerEventData):
    """Learning context event data."""

    context_id: UUID


class LearningPreferencesEventData(LearnerEventData):
    """Learning preference scope affected by an update."""

    context_id: UUID | None = None
    curriculum_association_id: UUID | None = None


EVENT_DATA_SCHEMAS: dict[EventType, type[BaseModel]] = {
    EventType.LEARNER_CREATED: LearnerEventData,
    EventType.LEARNER_ARCHIVED: LearnerEventData,
    EventType.LEARNER_RESTORED: LearnerEventData,
    EventType.LEARNER_ACCESS_REVOKED: LearnerAccessEventData,
    EventType.LEARNING_CONTEXT_ARCHIVED: LearningContextEventData,
    EventType.LEARNING_CONTEXT_RESTORED: LearningContextEventData,
    EventType.LEARNING_PREFERENCES_UPDATED: (LearningPreferencesEventData),
    EventType.LEARNER_DELETION_REQUESTED: LearnerEventData,
    EventType.LEARNING_CONTEXT_DELETION_REQUESTED: (LearningContextEventData),
}


class DomainEvent(BaseModel):
    """Common envelope for published domain events."""

    model_config = ConfigDict(extra="forbid")

    event_id: UUID
    event_type: EventType
    schema_version: Literal[1] = 1
    source: Literal["identity-profile"] = "identity-profile"
    occurred_at: datetime
    data: dict
