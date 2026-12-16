"""Persistence model for prerequisite."""

from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, ForeignKey, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base
from app.models.common import TimestampMixin, enum_type


class DependencyType(StrEnum):
    REQUIRED = "required"
    RECOMMENDED = "recommended"


class PrerequisiteProvenanceType(StrEnum):
    """Origin of a prerequisite relationship."""

    EXPLICIT = "explicit"
    INFERRED = "inferred"
    MANUAL = "manual"


class Prerequisite(TimestampMixin, Base):
    __tablename__ = "prerequisites"
    __table_args__ = (
        UniqueConstraint(
            "objective_id", "prerequisite_objective_id", name="uq_prerequisites_objective_pair"
        ),
        CheckConstraint("objective_id != prerequisite_objective_id", name="no_self_dependency"),
    )

    prerequisite_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default=uuid4
    )
    objective_id: Mapped[UUID] = mapped_column(ForeignKey("learning_objectives.objective_id"))
    prerequisite_objective_id: Mapped[UUID] = mapped_column(
        ForeignKey("learning_objectives.objective_id"), index=True
    )
    dependency_type: Mapped[DependencyType] = mapped_column(
        enum_type(DependencyType, "dependency_type")
    )
    provenance_type: Mapped[PrerequisiteProvenanceType] = mapped_column(
        enum_type(PrerequisiteProvenanceType, "prerequisite_provenance_type")
    )
    rationale: Mapped[str] = mapped_column(Text)
    source_references: Mapped[list[dict]] = mapped_column(
        JSONB, default=list, server_default=text("'[]'::jsonb")
    )
