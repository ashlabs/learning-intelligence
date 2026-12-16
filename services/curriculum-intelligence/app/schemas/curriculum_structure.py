"""API schemas for curriculum generation and structure review."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.schemas.curriculum import CurriculumTitle

NonEmptyText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1),
]


class StructureGenerationRequest(BaseModel):
    """Request asynchronous curriculum generation."""

    model_config = ConfigDict(extra="forbid")

    expected_revision: int = Field(ge=0)
    overwrite_existing: bool = False


class SourceReference(BaseModel):
    """Reference to an extracted curriculum source segment."""

    model_config = ConfigDict(extra="forbid")

    source_id: UUID
    segment_id: NonEmptyText
    reference_type: str | None = None
    page_number: int | None = Field(default=None, ge=1)
    start_line: int | None = Field(default=None, ge=1)
    end_line: int | None = Field(default=None, ge=1)
    heading_path: list[str] | None = None
    derivation: Literal["explicit", "inferred", "manual"]


class StructureElement(BaseModel):
    """Common editable attributes of curriculum elements."""

    model_config = ConfigDict(extra="forbid")

    title: CurriculumTitle
    description: str | None = None
    source_references: list[SourceReference] = Field(default_factory=list)


class LearningObjectiveContent(StructureElement):
    """Editable learning objective."""

    objective_id: UUID | None = None
    description: NonEmptyText
    success_criteria: list[NonEmptyText] = Field(min_length=1)


class TopicContent(StructureElement):
    """Editable topic containing learning objectives."""

    topic_id: UUID | None = None
    objectives: list[LearningObjectiveContent] = Field(default_factory=list)


class UnitContent(StructureElement):
    """Editable unit containing topics."""

    unit_id: UUID | None = None
    topics: list[TopicContent] = Field(default_factory=list)


class CurriculumStructureUpdate(BaseModel):
    """Save a complete reviewed curriculum structure."""

    model_config = ConfigDict(extra="forbid")

    expected_revision: int = Field(ge=0)
    units: list[UnitContent]


class CurriculumStructureResponse(BaseModel):
    """Current persisted curriculum structure."""

    curriculum_id: UUID
    draft_revision: int
    units: list[UnitContent]
