"""Curriculum association API contracts."""

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, model_validator

from app.models.curriculum_association import CurriculumAssociationStatus
from app.schemas.curriculum_publication import PublishedCurriculumResponse


class CurriculumAssociationCreate(BaseModel):
    """Request to associate a published curriculum with a context."""

    model_config = ConfigDict(extra="forbid")

    curriculum_id: UUID
    start_date: date | None = None
    end_date: date | None = None

    @model_validator(mode="after")
    def validate_dates(self):
        if (
            self.start_date is not None
            and self.end_date is not None
            and self.start_date > self.end_date
        ):
            raise ValueError("Start date cannot be after end date")

        return self


class CurriculumAssociationResponse(BaseModel):
    """Public representation of a curriculum association."""

    model_config = ConfigDict(from_attributes=True)

    curriculum_association_id: UUID
    curriculum_id: UUID
    learning_context_id: UUID
    associated_by_account_id: UUID
    status: CurriculumAssociationStatus
    start_date: date | None
    end_date: date | None
    created_at: datetime
    updated_at: datetime


class AssociatedPublishedCurriculumResponse(BaseModel):
    """Published curriculum with verified learner association."""

    learner_id: UUID
    association: CurriculumAssociationResponse
    published: PublishedCurriculumResponse
