"""Learner API request and response schemas."""

from datetime import datetime
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.learner import LearnerStatus
from app.models.learner_access import LearnerRole


class LearnerCreate(BaseModel):
    """Request to create a learner."""

    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    display_name: str = Field(min_length=1, max_length=120)
    timezone: str = Field(min_length=1, max_length=64)
    preferred_language: str = Field(
        default="en",
        min_length=2,
        max_length=35,
    )
    role: LearnerRole

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        """Require a valid IANA timezone identifier."""
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("Invalid timezone identifier") from exc

        return value


class LearnerResponse(BaseModel):
    """Public representation of a learner."""

    model_config = ConfigDict(from_attributes=True)

    learner_id: UUID
    display_name: str
    timezone: str
    preferred_language: str
    status: LearnerStatus
    created_at: datetime
    updated_at: datetime


class LearnerUpdate(BaseModel):
    """Partial update of a learner profile."""

    model_config = ConfigDict(
        str_strip_whitespace=True,
        extra="forbid",
    )

    display_name: str | None = Field(
        default=None,
        min_length=1,
        max_length=120,
    )

    timezone: str | None = Field(
        default=None,
        min_length=1,
        max_length=64,
    )

    preferred_language: str | None = Field(
        default=None,
        min_length=2,
        max_length=35,
    )

    status: LearnerStatus | None = None

    @field_validator(
        "display_name",
        "timezone",
        "preferred_language",
        "status",
    )
    @classmethod
    def reject_null_values(cls, value):
        """Reject explicit null values for required attributes."""
        if value is None:
            raise ValueError("Profile attributes cannot be null")

        return value

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value):
        """Require a valid IANA timezone."""
        if value is not None:
            try:
                ZoneInfo(value)
            except (ZoneInfoNotFoundError, ValueError) as error:
                raise ValueError("Invalid timezone") from error

        return value
