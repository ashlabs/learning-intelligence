"""Learning context persistence model."""

from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import DateTime, Enum, ForeignKey, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class LearningContextType(StrEnum):
    """Supported educational environment types."""

    SCHOOL = "school"
    TUTORING = "tutoring"
    SELF_DIRECTED = "self_directed"
    OTHER = "other"


class LearningContextStatus(StrEnum):
    """Supported learning context lifecycle states."""

    ACTIVE = "active"
    ARCHIVED = "archived"


class LearningContext(Base):
    """Provider-specific educational environment for a learner."""

    __tablename__ = "learning_contexts"
    __table_args__ = (
        UniqueConstraint("school_class_id", "learner_id", name="uq_learning_context_class_learner"),
    )

    school_class_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("identity_profile.school_classes.class_id"), nullable=True
    )

    context_id: Mapped[UUID] = mapped_column(
        primary_key=True,
        default=uuid4,
    )

    learner_id: Mapped[UUID] = mapped_column(
        ForeignKey("identity_profile.learners.learner_id"),
        nullable=False,
        index=True,
    )

    display_name: Mapped[str] = mapped_column(
        String(120),
        nullable=False,
    )

    provider_name: Mapped[str | None] = mapped_column(
        String(200),
        nullable=True,
    )

    context_type: Mapped[LearningContextType] = mapped_column(
        Enum(
            LearningContextType,
            name="learning_context_type",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda members: [member.value for member in members],
        ),
        nullable=False,
    )

    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    status: Mapped[LearningContextStatus] = mapped_column(
        Enum(
            LearningContextStatus,
            name="learning_context_status",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda members: [member.value for member in members],
        ),
        default=LearningContextStatus.ACTIVE,
        server_default=LearningContextStatus.ACTIVE.value,
        nullable=False,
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
