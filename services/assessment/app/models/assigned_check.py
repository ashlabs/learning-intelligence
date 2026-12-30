"""Teacher-assigned formative checks with a fixed published target snapshot."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, Index, String, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class AssignedCheck(Base):
    __tablename__ = "assigned_checks"
    __table_args__ = (
        CheckConstraint("curriculum_revision >= 0", name="valid_check_revision"),
        CheckConstraint(
            "jsonb_typeof(targets) = 'array' AND jsonb_array_length(targets) > 0",
            name="valid_check_targets",
        ),
        CheckConstraint("closed_at IS NULL OR closed_at >= assigned_at", name="check_close_order"),
        Index(
            "uq_assigned_check_open",
            "learner_id", "context_id", "curriculum_association_id",
            unique=True,
            postgresql_where=text("closed_at IS NULL"),
        ),
        Index("ix_assigned_checks_scope", "school_id", "class_id", "learner_id", "context_id"),
    )

    check_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    learner_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))
    context_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))
    curriculum_association_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))
    curriculum_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))
    school_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))
    class_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))
    assigned_by_account_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))
    curriculum_revision: Mapped[int]
    title: Mapped[str] = mapped_column(String(120))
    targets: Mapped[list[dict]] = mapped_column(JSONB)
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
    )
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
