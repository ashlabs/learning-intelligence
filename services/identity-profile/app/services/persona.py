"""Discover the personas available to an authenticated account."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.account import Account, AccountStatus
from app.models.learner_access import LearnerAccess, LearnerAccessStatus
from app.models.school import School, SchoolMembership
from app.schemas.account import AccountPersonaResponse


def list_account_personas(session: Session, account: Account) -> list[AccountPersonaResponse]:
    """Return active personal and institution-scoped roles without expanding access."""
    if account.status != AccountStatus.ACTIVE:
        raise PermissionError("Account is not active")

    personal_roles = session.scalars(
        select(LearnerAccess.role)
        .where(
            LearnerAccess.account_id == account.account_id,
            LearnerAccess.status == LearnerAccessStatus.ACTIVE,
        )
        .distinct()
        .order_by(LearnerAccess.role)
    ).all()

    memberships = session.execute(
        select(SchoolMembership.role, School.school_id, School.display_name)
        .join(School, SchoolMembership.school_id == School.school_id)
        .where(
            SchoolMembership.account_id == account.account_id,
            SchoolMembership.is_active.is_(True),
            School.is_active.is_(True),
        )
        .order_by(School.display_name, School.school_id, SchoolMembership.role)
    ).all()

    personas = [AccountPersonaResponse(role=role.value) for role in personal_roles]
    personas.extend(
        AccountPersonaResponse(
            role=role.value,
            school_id=school_id,
            school_name=school_name,
        )
        for role, school_id, school_name in memberships
    )
    return personas
