"""School workspace API schemas."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.school import SchoolRole
from app.schemas.learner import LearnerCreate


class SchoolClassCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    display_name: str = Field(min_length=1, max_length=120)


class SchoolClassResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    class_id: UUID
    school_id: UUID
    display_name: str
    is_active: bool


class SchoolStaffResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    membership_id: UUID
    account_id: UUID
    role: SchoolRole


class ClassLearnerResponse(BaseModel):
    """Minimal roster information; not authorization to access learning records."""

    model_config = ConfigDict(from_attributes=True)

    learner_id: UUID
    display_name: str


class SchoolLearnerCreate(BaseModel):
    """Onboard a new learner using existing initialized student and parent accounts."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    display_name: str = Field(min_length=1, max_length=120)
    student_account_id: UUID
    parent_account_id: UUID | None = None
    timezone: str = Field(default="UTC", min_length=1, max_length=64)
    preferred_language: str = Field(default="en", min_length=2, max_length=35)

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        return LearnerCreate.validate_timezone(value)
