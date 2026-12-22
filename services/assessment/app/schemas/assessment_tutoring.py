"""Learner-facing conversational tutoring contracts."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class TutorRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    request_id: UUID
    expected_turn: int = Field(default=0, ge=0)
    response: str | None = Field(default=None, min_length=1, max_length=256)


class TutorTurn(BaseModel):
    request_id: UUID
    learner_response: str | None
    evaluation: Literal["correct", "incorrect", "unrecognized"] | None
    action: str
    message: str
    question: str | None = None
    decision_source: Literal["model", "deterministic"]
    model: str | None = None
    created_at: datetime


class TutorSessionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    presentation_id: UUID
    status: Literal["active", "ready_for_answer"]
    turns: list[TutorTurn]
