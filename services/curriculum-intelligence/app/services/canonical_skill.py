"""Canonical skill catalog queries."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.canonical_skill import (
    CanonicalSkill,
    CanonicalSkillStatus,
)


def list_canonical_skills(
    session: Session,
    skill_status: CanonicalSkillStatus | None = None,
    subject: str | None = None,
) -> list[CanonicalSkill]:
    """Retrieve canonical skills with optional filters."""
    statement = select(CanonicalSkill)

    if skill_status is not None:
        statement = statement.where(CanonicalSkill.status == skill_status)

    if subject is not None:
        statement = statement.where(CanonicalSkill.subject == subject)

    statement = statement.order_by(CanonicalSkill.skill_code)

    return list(session.scalars(statement).all())


def get_canonical_skill(
    session: Session,
    skill_id: UUID,
) -> CanonicalSkill | None:
    """Retrieve a canonical skill by its stable identifier."""
    return session.get(CanonicalSkill, skill_id)
