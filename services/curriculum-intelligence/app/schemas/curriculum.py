"""Request and response schemas for curriculum management."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from app.models.curriculum import CurriculumStatus

CurriculumTitle = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=250),
]

SubjectName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=120),
]

GradeLevel = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=80),
]

ProviderName = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=250),
]

LanguageCode = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=35),
]


class CurriculumCreate(BaseModel):
    """Request to create a draft curriculum."""

    model_config = ConfigDict(extra="forbid")

    title: CurriculumTitle
    description: str | None = None
    subject: SubjectName
    grade_level: GradeLevel | None = None
    provider_name: ProviderName | None = None
    language: LanguageCode = "en"


class CurriculumUpdate(BaseModel):
    """Request to update draft curriculum metadata."""

    model_config = ConfigDict(extra="forbid")

    expected_revision: int = Field(ge=0)

    title: CurriculumTitle | None = None
    description: str | None = None
    subject: SubjectName | None = None
    grade_level: GradeLevel | None = None
    provider_name: ProviderName | None = None
    language: LanguageCode | None = None

    @model_validator(mode="after")
    def validate_update(self):
        """Prevent clearing mandatory curriculum attributes."""
        mandatory_fields = {"title", "subject", "language"}

        for field_name in mandatory_fields:
            if field_name in self.model_fields_set and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} cannot be null")

        return self


class CurriculumResponse(BaseModel):
    """Public representation of a curriculum."""

    model_config = ConfigDict(from_attributes=True)

    curriculum_id: UUID
    title: str
    description: str | None
    subject: str
    grade_level: str | None
    provider_name: str | None
    language: str
    created_by_account_id: UUID
    status: CurriculumStatus
    draft_revision: int
    approved_at: datetime | None
    approved_by_account_id: UUID | None
    created_at: datetime
    updated_at: datetime


class CurriculumListResponse(BaseModel):
    """Paginated curriculum collection."""

    items: list[CurriculumResponse]
    total: int = Field(ge=0)
    limit: int = Field(ge=1)
    offset: int = Field(ge=0)


class CurriculumRevisionRequest(BaseModel):
    """Revision requirement for curriculum lifecycle operations."""

    model_config = ConfigDict(extra="forbid")

    expected_revision: int = Field(ge=0)
