"""Learner creation and retrieval endpoints."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_active_account
from app.database.dependencies import get_database_session
from app.models.account import Account
from app.schemas.learner import LearnerCreate, LearnerResponse, LearnerUpdate
from app.schemas.learner_access import LearnerAccessResponse
from app.services.learner import (
    create_learner,
    get_learner,
    list_learners,
    update_learner,
)
from app.services.learner_access import list_learner_access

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


@router.patch(
    "/{learner_id}",
    response_model=LearnerResponse,
)
def update_learner_profile(
    learner_id: UUID,
    request: LearnerUpdate,
    session: Annotated[Session, Depends(get_database_session)],
    account: Annotated[Account, Depends(get_active_account)],
):
    """Update an authorized learner profile."""
    try:
        return update_learner(session, account, learner_id, request)

    except PermissionError as error:
        raise HTTPException(
            status_code=403,
            detail=str(error),
        ) from error
    except LookupError as error:
        raise HTTPException(
            status_code=404,
            detail=str(error),
        ) from error

    except ValueError as error:
        raise HTTPException(
            status_code=409,
            detail=str(error),
        ) from error


@router.get(
    "/{learner_id}/access",
    response_model=list[LearnerAccessResponse],
)
def retrieve_learner_access(
    learner_id: UUID,
    session: Annotated[Session, Depends(get_database_session)],
    account: Annotated[Account, Depends(get_active_account)],
):
    """Retrieve visible learner access relationships."""
    try:
        return list_learner_access(session, account, learner_id)

    except LookupError as error:
        raise HTTPException(
            status_code=404,
            detail=str(error),
        ) from error
