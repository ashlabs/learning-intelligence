"""School workspace API schemas."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.school import SchoolRole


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
