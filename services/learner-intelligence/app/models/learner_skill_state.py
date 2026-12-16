"""Persistence model for derived learner-skill state."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class LearnerSkillState(Base):
    """Derived performance state for one learner and canonical skill."""

    __tablename__ = "learner_skill_states"

    __table_args__ = (
        UniqueConstraint(
            "learner_id",
            "skill_code",
            name="uq_learner_skill_states_learner_code",
        ),
        UniqueConstraint(
            "learner_id",
            "skill_id",
            name="uq_learner_skill_states_learner_skill",
        ),
        CheckConstraint(
            "total_evidence_count >= 0",
            name="nonnegative_total_evidence",
        ),
        CheckConstraint(
            "correct_evidence_count BETWEEN 0 AND total_evidence_count",
            name="valid_correct_count",
        ),
        CheckConstraint(
            "independent_evidence_count BETWEEN 0 AND total_evidence_count",
            name="valid_independent_count",
        ),
        CheckConstraint(
            "independent_correct_count BETWEEN 0 AND independent_evidence_count "
            "AND independent_correct_count <= correct_evidence_count",
            name="valid_independent_correct_count",
        ),
        CheckConstraint(
            "eligible_opportunity_count BETWEEN 0 AND independent_evidence_count",
            name="valid_eligible_count",
        ),
        CheckConstraint(
            "current_correct_streak BETWEEN 0 AND eligible_opportunity_count "
            "AND current_correct_streak <= independent_correct_count",
            name="valid_correct_streak",
        ),
        CheckConstraint(
            "(criterion_attained_at IS NULL) = (criterion_attained_opportunity IS NULL)",
            name="criterion_metadata_pair",
        ),
        CheckConstraint(
            "criterion_attained_opportunity IS NULL OR "
            "criterion_attained_opportunity BETWEEN 3 AND eligible_opportunity_count",
            name="valid_criterion_opportunity",
        ),
        CheckConstraint(
            "revision >= 0",
            name="nonnegative_revision",
        ),
    )

    state_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    learner_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))
    skill_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))
    skill_code: Mapped[str] = mapped_column(String(80))

    total_evidence_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    correct_evidence_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    independent_evidence_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    independent_correct_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    eligible_opportunity_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    current_correct_streak: Mapped[int] = mapped_column(Integer, default=0, server_default="0")

    criterion_attained_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    criterion_attained_opportunity: Mapped[int | None] = mapped_column(Integer)
    last_evidence_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revision: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )
