"""Intermediate contracts for source-concept expansion."""

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.generated_curriculum import (
    GeneratedLearningObjective,
)


class ExpandedLearningObjective(GeneratedLearningObjective):
    """Learning objective associated with inventory concepts."""

    source_concept_ids: list[str] = Field(min_length=1)


class ExpandedTopic(BaseModel):
    """Generated objectives for an existing inventory topic."""

    model_config = ConfigDict(extra="forbid")

    topic_id: str = Field(min_length=1)
    objectives: list[ExpandedLearningObjective] = Field(
        min_length=1,
    )


class ExpandedUnit(BaseModel):
    """Expanded objectives for one curriculum unit."""

    model_config = ConfigDict(extra="forbid")

    unit_id: str = Field(min_length=1)
    topics: list[ExpandedTopic] = Field(min_length=1)
