"""Presentation-scoped tutoring conversation."""

from uuid import UUID

from sqlalchemy import ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class TutoringSession(Base):
    __tablename__ = "tutoring_sessions"

    presentation_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey(
            "assessment.assessment_presentations.presentation_id",
            ondelete="CASCADE",
        ),
        primary_key=True,
    )

    status: Mapped[str] = mapped_column(String(32))
    step_index: Mapped[int] = mapped_column(Integer)
    missed_attempts: Mapped[int] = mapped_column(Integer)
    turns: Mapped[list[dict]] = mapped_column(JSONB)
