"""Intermediate contracts for curriculum source inventories."""

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.generated_curriculum import GeneratedContent


class SourceConcept(BaseModel):
    """Educational concept explicitly identified in source material."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    text: str = Field(min_length=1)
    source_segment_id: str = Field(min_length=1)
    scope_constraints: list[str] = Field(default_factory=list)


class InventoryTopic(GeneratedContent):
    """Curriculum topic containing source concepts."""

    concepts: list[SourceConcept] = Field(min_length=1)


class InventoryUnit(GeneratedContent):
    """Curriculum unit containing identified topics."""

    topics: list[InventoryTopic] = Field(min_length=1)


class CurriculumInventory(BaseModel):
    """Intermediate inventory of educational source content."""

    model_config = ConfigDict(extra="forbid")

    units: list[InventoryUnit] = Field(min_length=1)
