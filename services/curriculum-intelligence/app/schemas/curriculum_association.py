"""Curriculum association API contracts."""

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.curriculum_association import CurriculumAssociationStatus
from app.schemas.curriculum_publication import PublishedCurriculumResponse


class UnitMilestone(BaseModel):
    """Educator-defined target date for one published unit."""

    model_config = ConfigDict(extra="forbid")

    unit_id: UUID
    target_date: date


class CurriculumMilestoneUpdate(BaseModel):
    """Replace the unit milestone schedule for one association."""

    model_config = ConfigDict(extra="forbid")

    unit_milestones: list[UnitMilestone]

    @field_validator("unit_milestones")
    @classmethod
    def validate_unique_units(cls, milestones: list[UnitMilestone]) -> list[UnitMilestone]:
        if len({milestone.unit_id for milestone in milestones}) != len(milestones):
            raise ValueError("Each unit may have only one milestone")
        return milestones


class CurriculumAssociationCreate(CurriculumMilestoneUpdate):
    """Request to associate a published curriculum with a context."""

    unit_milestones: list[UnitMilestone] = Field(default_factory=list)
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
    unit_milestones: list[UnitMilestone] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class AssociatedPublishedCurriculumResponse(BaseModel):
    """Published curriculum with verified learner association."""

    learner_id: UUID
    association: CurriculumAssociationResponse
    published: PublishedCurriculumResponse
