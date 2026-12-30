"""Contracts for teacher-assigned, independently graded formative skill checks."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class AssignCheckRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    title: str = Field(min_length=1, max_length=120)
    curriculum_revision: int = Field(ge=0, strict=True)


class CheckTarget(BaseModel):
    objective_id: UUID
    objective_title: str
    skill_id: UUID
    skill_code: str
    alignment: Literal["direct", "partial"]


class CheckTargetResult(CheckTarget):
    outcome: Literal["correct", "incorrect", "unassessed"]
    evidence_pending: bool = False


class AssignedCheckResponse(BaseModel):
    check_id: UUID
    title: str
    curriculum_revision: int
    assigned_at: datetime
    closed_at: datetime | None
    current_revision: bool
    checked: int
    correct: int
    targets: list[CheckTargetResult]
