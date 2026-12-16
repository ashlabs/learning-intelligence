"""Structured contracts for canonical skill mapping generation."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.skill_mapping import AlignmentType
from app.schemas.curriculum_structure import NonEmptyText


class CanonicalSkillInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    skill_code: NonEmptyText
    name: NonEmptyText
    description: NonEmptyText
    subject: NonEmptyText


class SkillMappingObjectiveInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    objective_id: NonEmptyText
    unit_title: NonEmptyText
    topic_title: NonEmptyText
    title: NonEmptyText
    description: NonEmptyText
    success_criteria: list[NonEmptyText] = Field(min_length=1)


class SkillMappingGenerationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    objectives: list[SkillMappingObjectiveInput] = Field(min_length=1)
    canonical_skills: list[CanonicalSkillInput] = Field(min_length=1)


class GeneratedSkillMapping(BaseModel):
    model_config = ConfigDict(extra="forbid")

    skill_code: NonEmptyText
    alignment_type: AlignmentType
    rationale: NonEmptyText


class ObjectiveSkillMappingResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    objective_id: NonEmptyText
    suggested_resolution: Literal["mapped", "unsupported", "ambiguous"]
    resolution_rationale: NonEmptyText
    mappings: list[GeneratedSkillMapping]


class SkillMappingGenerationOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    results: list[ObjectiveSkillMappingResult] = Field(min_length=1)
