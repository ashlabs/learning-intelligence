"""Account-to-learner access relationship model."""

from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import (
    DateTime,
    Enum,
    ForeignKey,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class LearnerRole(StrEnum):
    """Supported account roles within a learner relationship."""

    PARENT = "parent"
    STUDENT = "student"


class LearnerAccessStatus(StrEnum):
    """Supported learner access lifecycle states."""

    ACTIVE = "active"
    REVOKED = "revoked"


class LearnerAccess(Base):
    """Authorized relationship between an account and a learner."""

    __tablename__ = "learner_access"

    __table_args__ = (
        UniqueConstraint(
            "account_id",
            "learner_id",
            "role",
            name="uq_learner_access_account_learner_role",
        ),
    )

    learner_access_id: Mapped[UUID] = mapped_column(
        primary_key=True,
        default=uuid4,
    )

    account_id: Mapped[UUID] = mapped_column(
        ForeignKey("identity_profile.accounts.account_id"),
        nullable=False,
    )

    learner_id: Mapped[UUID] = mapped_column(
        ForeignKey("identity_profile.learners.learner_id"),
        nullable=False,
        index=True,
    )

    role: Mapped[LearnerRole] = mapped_column(
        Enum(
            LearnerRole,
            name="learner_role",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda members: [member.value for member in members],
        ),
        nullable=False,
    )

    status: Mapped[LearnerAccessStatus] = mapped_column(
        Enum(
            LearnerAccessStatus,
            name="learner_access_status",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda members: [member.value for member in members],
        ),
        default=LearnerAccessStatus.ACTIVE,
        server_default=LearnerAccessStatus.ACTIVE.value,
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
