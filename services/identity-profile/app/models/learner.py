"""Learner persistence model."""

from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import DateTime, Enum, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class LearnerStatus(StrEnum):
    """Supported learner lifecycle states."""

    ACTIVE = "active"
    ARCHIVED = "archived"


class Learner(Base):
    """Pseudonymous learner identity."""

    __tablename__ = "learners"

    learner_id: Mapped[UUID] = mapped_column(
        primary_key=True,
        default=uuid4,
    )

    display_name: Mapped[str] = mapped_column(
        String(120),
        nullable=False,
    )

    timezone: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )

    preferred_language: Mapped[str] = mapped_column(
        String(35),
        nullable=False,
    )

    status: Mapped[LearnerStatus] = mapped_column(
        Enum(
            LearnerStatus,
            name="learner_status",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda members: [member.value for member in members],
        ),
        default=LearnerStatus.ACTIVE,
        server_default=LearnerStatus.ACTIVE.value,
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
