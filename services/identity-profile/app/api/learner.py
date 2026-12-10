"""Learner creation and retrieval endpoints."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_active_account
from app.database.dependencies import get_database_session
from app.models.account import Account
from app.schemas.learner import LearnerCreate, LearnerResponse
from app.services.learner import (
    create_learner,
    get_learner,
    list_learners,
)

router = APIRouter(
    prefix="/api/v1/learners",
    tags=["Learners"],
)


@router.post(
    "",
    response_model=LearnerResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_current_learner(
    request: LearnerCreate,
    account: Annotated[Account, Depends(get_active_account)],
    session: Annotated[Session, Depends(get_database_session)],
) -> LearnerResponse:
    """Create a learner and grant initial account access."""
    learner = create_learner(
        session=session,
        account=account,
        display_name=request.display_name,
        timezone=request.timezone,
        preferred_language=request.preferred_language,
        role=request.role,
    )

    return LearnerResponse.model_validate(learner)


@router.get("", response_model=list[LearnerResponse])
def list_current_learners(
    account: Annotated[Account, Depends(get_active_account)],
    session: Annotated[Session, Depends(get_database_session)],
) -> list[LearnerResponse]:
    """List learners accessible to the current account."""
    return [LearnerResponse.model_validate(learner) for learner in list_learners(session, account)]


@router.get("/{learner_id}", response_model=LearnerResponse)
def retrieve_learner(
    learner_id: UUID,
    account: Annotated[Account, Depends(get_active_account)],
    session: Annotated[Session, Depends(get_database_session)],
) -> LearnerResponse:
    """Retrieve an authorized learner."""
    learner = get_learner(session, account, learner_id)

    if learner is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Learner not found",
        )

    return LearnerResponse.model_validate(learner)
