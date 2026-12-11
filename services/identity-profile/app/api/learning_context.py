"""Learning context creation and retrieval endpoints."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_active_account
from app.database.dependencies import get_database_session
from app.models.account import Account
from app.schemas.learning_context import (
    LearningContextCreate,
    LearningContextResponse,
    LearningContextUpdate,
)
from app.services.learning_context import (
    create_learning_context,
    get_learning_context,
    list_learning_contexts,
    update_learning_context,
)

router = APIRouter(
    prefix="/api/v1/learners/{learner_id}/contexts",
    tags=["Learning Contexts"],
)


@router.post(
    "",
    response_model=LearningContextResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_context(
    learner_id: UUID,
    request: LearningContextCreate,
    account: Annotated[Account, Depends(get_active_account)],
    session: Annotated[Session, Depends(get_database_session)],
) -> LearningContextResponse:
    """Create a context for an authorized learner."""
    try:
        context = create_learning_context(
            session=session,
            account=account,
            learner_id=learner_id,
            display_name=request.display_name,
            context_type=request.context_type,
            provider_name=request.provider_name,
            description=request.description,
        )

    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Learner not found",
        ) from exc

    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Learner is not active",
        ) from exc

    return LearningContextResponse.model_validate(context)


@router.get("", response_model=list[LearningContextResponse])
def list_contexts(
    learner_id: UUID,
    account: Annotated[Account, Depends(get_active_account)],
    session: Annotated[Session, Depends(get_database_session)],
) -> list[LearningContextResponse]:
    """List contexts belonging to an authorized learner."""
    try:
        contexts = list_learning_contexts(session, account, learner_id)

    except LookupError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Learner not found",
        ) from exc

    return [LearningContextResponse.model_validate(context) for context in contexts]


@router.get(
    "/{context_id}",
    response_model=LearningContextResponse,
)
def retrieve_context(
    learner_id: UUID,
    context_id: UUID,
    account: Annotated[Account, Depends(get_active_account)],
    session: Annotated[Session, Depends(get_database_session)],
) -> LearningContextResponse:
    """Retrieve a context belonging to an authorized learner."""
    context = get_learning_context(session, account, learner_id, context_id)

    if context is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Learning context not found",
        )

    return LearningContextResponse.model_validate(context)


@router.patch(
    "/{context_id}",
    response_model=LearningContextResponse,
)
def update_context(
    learner_id: UUID,
    context_id: UUID,
    request: LearningContextUpdate,
    session: Annotated[Session, Depends(get_database_session)],
    account: Annotated[Account, Depends(get_active_account)],
):
    """Update an authorized learning context."""
    try:
        return update_learning_context(
            session,
            account,
            learner_id,
            context_id,
            request,
        )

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
