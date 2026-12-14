"""Structured output contracts for AI curriculum generation."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class GeneratedContent(BaseModel):
    """Common attributes of generated curriculum content."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    title: str = Field(min_length=1, max_length=250)
    description: str = Field(min_length=1)

    source_segment_ids: list[str] = Field(min_length=1)

    derivation: Literal["explicit", "inferred"]


class GeneratedLearningObjective(GeneratedContent):
    """A generated measurable learning objective."""

    success_criteria: list[str] = Field(
        min_length=1,
        max_length=5,
    )


class GeneratedTopic(GeneratedContent):
    """A generated curriculum topic."""

    objectives: list[GeneratedLearningObjective] = Field(min_length=1)


class GeneratedUnit(GeneratedContent):
    """A generated curriculum unit."""

    topics: list[GeneratedTopic] = Field(min_length=1)


class GeneratedCurriculum(BaseModel):
    """Complete AI-generated curriculum structure."""

    model_config = ConfigDict(extra="forbid")

    units: list[GeneratedUnit] = Field(min_length=1)
