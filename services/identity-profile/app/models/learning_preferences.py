"""Learning preferences persistence model."""

from datetime import date, datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class LearningPreferences(Base):
    """Preferences at learner, context or curriculum scope."""

    __tablename__ = "learning_preferences"

    __table_args__ = (
        UniqueConstraint(
            "learner_id",
            "context_id",
            "curriculum_association_id",
            name="uq_learning_preferences_scope",
            postgresql_nulls_not_distinct=True,
        ),
        CheckConstraint(
            "curriculum_association_id IS NULL OR context_id IS NOT NULL",
            name="valid_preference_scope",
        ),
        CheckConstraint(
            "preferred_session_duration > 0",
            name="positive_session_duration",
        ),
        CheckConstraint(
            "preferred_learning_days_per_week BETWEEN 1 AND 7",
            name="valid_learning_days",
        ),
        CheckConstraint(
            "preferred_sessions_per_week > 0",
            name="positive_session_frequency",
        ),
    )

    preference_id: Mapped[UUID] = mapped_column(
        primary_key=True,
        default=uuid4,
    )

    learner_id: Mapped[UUID] = mapped_column(
        ForeignKey("identity_profile.learners.learner_id"),
        nullable=False,
    )

    context_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("identity_profile.learning_contexts.context_id"),
        nullable=True,
    )

    curriculum_association_id: Mapped[UUID | None] = mapped_column(
        nullable=True,
    )

    available_time_windows: Mapped[list[dict] | None] = mapped_column(
        JSON(none_as_null=True),
        nullable=True,
    )

    preferred_session_duration: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    preferred_learning_days_per_week: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    preferred_sessions_per_week: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    target_completion_date: Mapped[date | None] = mapped_column(
        Date,
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
