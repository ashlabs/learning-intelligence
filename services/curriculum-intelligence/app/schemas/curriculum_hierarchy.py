"""Structured contracts for curriculum hierarchy identification."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class CurriculumUnitGroup(BaseModel):
    """A curriculum unit and its associated source evidence."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    title: str = Field(min_length=1, max_length=250)

    derivation: Literal["explicit", "inferred"]

    heading_fragment_ids: list[str]

    content_fragment_ids: list[str] = Field(
        min_length=1,
    )


class RejectedHeading(BaseModel):
    """A classified heading rejected during hierarchy identification."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    fragment_id: str = Field(min_length=1)
    rationale: str = Field(min_length=1)


class CurriculumHierarchy(BaseModel):
    """Document-level curriculum hierarchy and evidence assignments."""

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )

    units: list[CurriculumUnitGroup] = Field(min_length=1)

    rejected_headings: list[RejectedHeading]

    shared_context_fragment_ids: list[str]
