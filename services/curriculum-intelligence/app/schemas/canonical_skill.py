"""Response schemas for canonical skills."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.models.canonical_skill import CanonicalSkillStatus


class CanonicalSkillResponse(BaseModel):
    """Canonical skill definition returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    skill_id: UUID
    skill_code: str
    name: str
    description: str
    subject: str
    external_references: dict
    status: CanonicalSkillStatus
    created_at: datetime
    updated_at: datetime
