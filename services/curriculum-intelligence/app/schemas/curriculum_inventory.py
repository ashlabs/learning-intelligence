"""Intermediate contracts for curriculum source inventories."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.generated_curriculum import GeneratedContent


class FragmentDisposition(BaseModel):
    """Classification and treatment of an original source fragment."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    fragment_id: str = Field(min_length=1)

    classification: Literal[
        "educational_concept",
        "structural_heading",
        "scope_restriction",
        "educational_context",
        "administrative_content",
        "extraction_noise",
    ]

    rationale: str = Field(min_length=1)


class InventoryScopeRestriction(BaseModel):
    """Source-grounded restriction applicable to a concept."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    text: str = Field(min_length=1)
    source_fragment_ids: list[str] = Field(min_length=1)


class SourceConcept(BaseModel):
    """Educational concept explicitly identified in source material."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    text: str = Field(min_length=1)
    source_segment_id: str = Field(min_length=1)
    scope_constraints: list[str] = Field(default_factory=list)
    source_fragment_ids: list[str] = Field(default_factory=list)
    scope_restrictions: list[InventoryScopeRestriction] = Field(default_factory=list)


class InventoryTopic(GeneratedContent):
    """Curriculum topic containing source concepts."""

    concepts: list[SourceConcept] = Field(min_length=1)
    source_fragment_ids: list[str] = Field(default_factory=list)


class InventoryUnit(GeneratedContent):
    """Curriculum unit containing identified topics."""

    topics: list[InventoryTopic] = Field(min_length=1)
    source_fragment_ids: list[str] = Field(default_factory=list)


class CurriculumInventory(BaseModel):
    """Intermediate inventory of educational source content."""

    model_config = ConfigDict(extra="forbid")

    units: list[InventoryUnit] = Field(min_length=1)
    fragment_dispositions: list[FragmentDisposition] = Field(default_factory=list)
