"""School identity and institution-scoped staff membership."""

from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import Boolean, Enum, ForeignKey, String, UniqueConstraint, true
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class SchoolRole(StrEnum):
    """Staff roles scoped to a school rather than to a learner."""

    TEACHER = "teacher"
    ADMINISTRATOR = "administrator"


class School(Base):
    """An educational institution."""

    __tablename__ = "schools"

    school_id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    display_name: Mapped[str] = mapped_column(String(120), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true()
    )


class SchoolMembership(Base):
    """An account's staff role in a specific institution."""

    __tablename__ = "school_memberships"
    __table_args__ = (
        UniqueConstraint(
            "school_id", "account_id", "role", name="uq_school_membership_school_account_role"
        ),
    )

    membership_id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    school_id: Mapped[UUID] = mapped_column(
        ForeignKey("identity_profile.schools.school_id"), nullable=False, index=True
    )
    account_id: Mapped[UUID] = mapped_column(
        ForeignKey("identity_profile.accounts.account_id"), nullable=False, index=True
    )
    role: Mapped[SchoolRole] = mapped_column(
        Enum(
            SchoolRole,
            name="school_role",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda members: [member.value for member in members],
        ),
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true()
    )
