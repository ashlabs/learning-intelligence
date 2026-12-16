"""API schemas for prerequisite generation and review."""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.prerequisite import (
    DependencyType,
    PrerequisiteProvenanceType,
)
from app.schemas.curriculum_structure import (
    NonEmptyText,
    SourceReference,
)


class PrerequisiteGenerationRequest(BaseModel):
    """Request asynchronous prerequisite generation."""

    model_config = ConfigDict(extra="forbid")

    expected_revision: int = Field(ge=0)
    overwrite_existing: bool = False


class PrerequisitePair(BaseModel):
    """Directed dependency between two learning objectives."""

    model_config = ConfigDict(extra="forbid")

    objective_id: UUID
    prerequisite_objective_id: UUID


class PrerequisiteContent(PrerequisitePair):
    """Editable prerequisite relationship."""

    dependency_type: DependencyType
    rationale: NonEmptyText
    source_references: list[SourceReference] = Field(default_factory=list)


class PrerequisiteResponse(PrerequisiteContent):
    """Persisted prerequisite relationship."""

    prerequisite_id: UUID
    provenance_type: PrerequisiteProvenanceType


class PrerequisiteGraphUpdate(BaseModel):
    """Save a complete reviewed prerequisite graph."""

    model_config = ConfigDict(extra="forbid")

    expected_revision: int = Field(ge=0)
    prerequisites: list[PrerequisiteContent]


class PrerequisiteGraphResponse(BaseModel):
    """Current persisted prerequisite graph."""

    curriculum_id: UUID
    draft_revision: int
    prerequisites: list[PrerequisiteResponse]
    redundant_relationships: list[PrerequisitePair] = Field(default_factory=list)
