"""Persistence model for curriculum association."""

from datetime import date
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, Date, ForeignKey, Index, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base
from app.models.common import TimestampMixin, enum_type


class CurriculumAssociationStatus(StrEnum):
    ACTIVE = "active"
    COMPLETED = "completed"
    ARCHIVED = "archived"


class CurriculumAssociation(TimestampMixin, Base):
    __tablename__ = "curriculum_associations"
    __table_args__ = (
        CheckConstraint(
            "start_date IS NULL OR end_date IS NULL OR start_date <= end_date",
            name="valid_participation_dates",
        ),
        Index(
            "uq_curriculum_associations_active_pair",
            "learning_context_id",
            "curriculum_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
    )

    curriculum_association_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    curriculum_id: Mapped[UUID] = mapped_column(ForeignKey("curricula.curriculum_id"), index=True)
    learning_context_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), index=True)
    associated_by_account_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))
    status: Mapped[CurriculumAssociationStatus] = mapped_column(
        enum_type(CurriculumAssociationStatus, "association_status"),
        default=CurriculumAssociationStatus.ACTIVE,
        server_default="active",
    )
    start_date: Mapped[date | None] = mapped_column(Date)
    end_date: Mapped[date | None] = mapped_column(Date)
    unit_milestones: Mapped[list[dict]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
