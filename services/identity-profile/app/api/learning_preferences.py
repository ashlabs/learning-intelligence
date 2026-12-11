"""Learning preference REST endpoints."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from app.api.dependencies import get_active_account
from app.database.dependencies import get_database_session
from app.models.account import Account
from app.schemas.learning_preferences import (
    LearningPreferencesResponse,
    LearningPreferencesWrite,
    ResolvedLearningPreferencesResponse,
)
from app.services.learning_preferences import (
    delete_preferences,
    get_preferences,
    get_resolved_preferences,
    patch_preferences,
    replace_preferences,
)

router = APIRouter(
    prefix="/api/v1/learners",
    tags=["Learning Preferences"],
)

LEARNER_PATH = "/{learner_id}/preferences"
CONTEXT_PATH = "/{learner_id}/contexts/{context_id}/preferences"

DatabaseSession = Annotated[Session, Depends(get_database_session)]
ActiveAccount = Annotated[Account, Depends(get_active_account)]

PreferenceResponse = LearningPreferencesResponse | ResolvedLearningPreferencesResponse


def validate_route_scope(request: Request) -> None:
    """Reject context identifiers supplied as query parameters."""
    if "context_id" in request.query_params:
        raise HTTPException(
            status_code=400,
            detail="Context must be specified in the resource path",
        )


@router.get(LEARNER_PATH, response_model=PreferenceResponse)
@router.get(CONTEXT_PATH, response_model=PreferenceResponse)
def retrieve_preferences(
    learner_id: UUID,
    session: DatabaseSession,
    account: ActiveAccount,
    http_request: Request,
    context_id: UUID | None = None,
    resolved: bool = False,
):
    """Retrieve explicit or resolved learning preferences."""
    validate_route_scope(http_request)
    try:
        if resolved:
            return get_resolved_preferences(session, account, learner_id, context_id)

        preferences = get_preferences(session, account, learner_id, context_id)

        if preferences is None:
            raise HTTPException(
                status_code=404,
                detail="Explicit preferences not found",
            )

        return preferences

    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.put(
    LEARNER_PATH,
    response_model=LearningPreferencesResponse,
)
@router.put(
    CONTEXT_PATH,
    response_model=LearningPreferencesResponse,
)
def put_preferences(
    learner_id: UUID,
    request: LearningPreferencesWrite,
    session: DatabaseSession,
    account: ActiveAccount,
    http_request: Request,
    context_id: UUID | None = None,
):
    """Create or replace explicit learning preferences."""
    validate_route_scope(http_request)
    try:
        return replace_preferences(session, account, learner_id, request, context_id)
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.patch(
    LEARNER_PATH,
    response_model=LearningPreferencesResponse,
)
@router.patch(
    CONTEXT_PATH,
    response_model=LearningPreferencesResponse,
)
def update_preferences(
    learner_id: UUID,
    request: LearningPreferencesWrite,
    session: DatabaseSession,
    account: ActiveAccount,
    http_request: Request,
    context_id: UUID | None = None,
):
    """Update selected learning preferences."""
    validate_route_scope(http_request)
    try:
        return patch_preferences(session, account, learner_id, request, context_id)
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.delete(LEARNER_PATH, status_code=204)
@router.delete(CONTEXT_PATH, status_code=204)
def remove_preferences(
    learner_id: UUID,
    session: DatabaseSession,
    account: ActiveAccount,
    http_request: Request,
    context_id: UUID | None = None,
):
    """Remove explicit preferences from the requested scope."""
    validate_route_scope(http_request)
    try:
        delete_preferences(session, account, learner_id, context_id)
        return Response(status_code=204)

    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
