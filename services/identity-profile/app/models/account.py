"""Account persistence model."""

from datetime import datetime
from enum import StrEnum
from uuid import UUID, uuid4

from sqlalchemy import DateTime, Enum, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class AccountStatus(StrEnum):
    """Supported account lifecycle states."""

    ACTIVE = "active"
    SUSPENDED = "suspended"
    DEACTIVATED = "deactivated"


class Account(Base):
    """Internal reference to an authenticated external identity."""

    __tablename__ = "accounts"

    __table_args__ = (
        UniqueConstraint(
            "identity_provider_issuer",
            "identity_provider_subject",
            name="uq_accounts_external_identity",
        ),
    )

    account_id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)

    identity_provider_issuer: Mapped[str] = mapped_column(String(512), nullable=False)

    identity_provider_subject: Mapped[str] = mapped_column(String(255), nullable=False)

    status: Mapped[AccountStatus] = mapped_column(
        Enum(
            AccountStatus,
            name="account_status",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda members: [member.value for member in members],
        ),
        nullable=False,
        default=AccountStatus.ACTIVE,
        server_default=AccountStatus.ACTIVE.value,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
