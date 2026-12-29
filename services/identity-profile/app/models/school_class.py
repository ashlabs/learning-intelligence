"""Classes, teacher assignments, and enrolled learners."""

from uuid import UUID, uuid4

from sqlalchemy import Boolean, ForeignKey, String, UniqueConstraint, true
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class SchoolClass(Base):
    """A class belonging to one institution."""

    __tablename__ = "school_classes"
    __table_args__ = (
        UniqueConstraint("school_id", "display_name", name="uq_school_class_name"),
    )

    class_id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    school_id: Mapped[UUID] = mapped_column(
        ForeignKey("identity_profile.schools.school_id"), nullable=False, index=True
    )
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true()
    )


class ClassTeacherAssignment(Base):
    """Assignment of a school teacher membership to a class."""

    __tablename__ = "class_teacher_assignments"

    class_id: Mapped[UUID] = mapped_column(
        ForeignKey("identity_profile.school_classes.class_id"), primary_key=True
    )
    membership_id: Mapped[UUID] = mapped_column(
        ForeignKey("identity_profile.school_memberships.membership_id"),
        primary_key=True,
        index=True,
    )


class ClassEnrollment(Base):
    """Explicit enrollment of a learner in a class."""

    __tablename__ = "class_enrollments"

    class_id: Mapped[UUID] = mapped_column(
        ForeignKey("identity_profile.school_classes.class_id"), primary_key=True
    )
    learner_id: Mapped[UUID] = mapped_column(
        ForeignKey("identity_profile.learners.learner_id"), primary_key=True, index=True
    )
