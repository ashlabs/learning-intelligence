"""Processed deletion requests and replay protection."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, Index, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class ProcessedDeletionEvent(Base):
    __tablename__ = "processed_deletion_events"

    __table_args__ = (
        Index(
            "ix_processed_deletion_learner_context",
            "learner_id",
            "context_id",
        ),
    )

    event_id: Mapped[UUID] = mapped_column(primary_key=True)
    event_type: Mapped[str] = mapped_column(String(120))
    learner_id: Mapped[UUID]
    context_id: Mapped[UUID | None]

    processed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
