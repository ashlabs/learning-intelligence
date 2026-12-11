"""Learning preference request and response schemas."""

from datetime import date, datetime, time
from itertools import pairwise
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)


class AvailabilityWindow(BaseModel):
    """Recurring weekly learning availability."""

    model_config = ConfigDict(extra="forbid")

    day_of_week: int = Field(ge=1, le=7)
    start_time: time
    end_time: time

    @model_validator(mode="after")
    def validate_time_window(self):
        """Require a valid same-day local time interval."""
        if self.start_time.tzinfo or self.end_time.tzinfo:
            raise ValueError("Availability must use local time")

        if self.start_time >= self.end_time:
            raise ValueError("End time must follow start time")

        return self


class LearningPreferencesWrite(BaseModel):
    """Explicit preference values for a specific scope."""

    model_config = ConfigDict(extra="forbid")

    available_time_windows: list[AvailabilityWindow] | None = None

    preferred_session_duration: int | None = Field(
        default=None,
        gt=0,
    )

    preferred_learning_days_per_week: int | None = Field(
        default=None,
        ge=1,
        le=7,
    )

    preferred_sessions_per_week: int | None = Field(
        default=None,
        gt=0,
    )

    target_completion_date: date | None = None

    @field_validator("available_time_windows")
    @classmethod
    def validate_availability(cls, windows):
        """Reject overlapping weekly availability windows."""
        if windows is None:
            return None

        ordered = sorted(
            windows,
            key=lambda window: (
                window.day_of_week,
                window.start_time,
            ),
        )

        for previous, current in pairwise(ordered):
            if (
                previous.day_of_week == current.day_of_week
                and previous.end_time > current.start_time
            ):
                raise ValueError("Availability windows must not overlap")

        return ordered


class LearningPreferencesResponse(LearningPreferencesWrite):
    """Persisted learning preferences."""

    model_config = ConfigDict(from_attributes=True)

    preference_id: UUID
    learner_id: UUID
    context_id: UUID | None
    curriculum_association_id: UUID | None
    created_at: datetime
    updated_at: datetime


class ResolvedLearningPreferencesResponse(BaseModel):
    """Effective learning preferences and contributing scopes."""

    values: LearningPreferencesWrite
    sources: dict[str, list[str] | None]
