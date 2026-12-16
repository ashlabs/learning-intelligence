"""Persistence model for canonical skill."""

from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import String, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base
from app.models.common import TimestampMixin, enum_type


class CanonicalSkillStatus(StrEnum):
    ACTIVE = "active"
    RETIRED = "retired"


class CanonicalSkill(TimestampMixin, Base):
    __tablename__ = "canonical_skills"

    skill_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    skill_code: Mapped[str] = mapped_column(String(80), unique=True)
    name: Mapped[str] = mapped_column(String(250))
    description: Mapped[str] = mapped_column(Text)
    subject: Mapped[str] = mapped_column(String(120))
    external_references: Mapped[dict] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb")
    )
    status: Mapped[CanonicalSkillStatus] = mapped_column(
        enum_type(CanonicalSkillStatus, "canonical_skill_status"),
        default=CanonicalSkillStatus.ACTIVE,
        server_default="active",
    )
