"""Read-only canonical skill catalog endpoints."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_active_account
from app.database.dependencies import get_database_session
from app.models.canonical_skill import CanonicalSkillStatus
from app.schemas.canonical_skill import CanonicalSkillResponse
from app.services.canonical_skill import (
    get_canonical_skill,
    list_canonical_skills,
)

router = APIRouter(
    prefix="/api/v1/canonical-skills",
    tags=["Canonical Skills"],
    dependencies=[Depends(get_active_account)],
)


@router.get("", response_model=list[CanonicalSkillResponse])
def list_skills(
    session: Annotated[Session, Depends(get_database_session)],
    skill_status: Annotated[
        CanonicalSkillStatus | None,
        Query(alias="status"),
    ] = None,
    subject: str | None = None,
):
    """List canonical skills."""
    return list_canonical_skills(
        session,
        skill_status=skill_status,
        subject=subject,
    )


@router.get("/{skill_id}", response_model=CanonicalSkillResponse)
def get_skill(
    skill_id: UUID,
    session: Annotated[Session, Depends(get_database_session)],
):
    """Retrieve a canonical skill definition."""
    skill = get_canonical_skill(session, skill_id)

    if skill is None:
        raise HTTPException(
            status_code=404,
            detail="Canonical skill not found",
        )

    return skill
