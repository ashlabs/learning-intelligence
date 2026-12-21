"""Learner-facing assistance contracts."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.models.assistance_event import AssistanceTrigger, AssistanceType


class AssistanceContent(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    message: str
    steps: tuple[str, ...] = ()
    reveals_solution: bool = False


class AssistanceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    assistance_id: UUID


class AssistanceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    assistance_id: UUID
    presentation_id: UUID
    assistance_type: AssistanceType
    triggered_by: AssistanceTrigger
    sequence_number: int
    content: AssistanceContent
    created_at: datetime
