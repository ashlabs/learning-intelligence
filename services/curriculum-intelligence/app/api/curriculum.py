"""Curriculum management API endpoints."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from app.api.dependencies import get_active_account
from app.database.dependencies import get_database_session
from app.integrations.identity_profile import ActiveAccount
from app.models.curriculum import CurriculumStatus
from app.schemas.curriculum import (
    CurriculumCreate,
    CurriculumListResponse,
    CurriculumResponse,
    CurriculumUpdate,
)
from app.services.curriculum import (
    CurriculumNotFoundError,
    CurriculumRevisionError,
    CurriculumStateError,
    create_curriculum,
    delete_curriculum,
    get_curriculum,
    list_curricula,
    update_curriculum,
)

router = APIRouter(
    prefix="/api/v1/curricula",
    tags=["Curricula"],
)

DatabaseSession = Annotated[
    Session,
    Depends(get_database_session),
]

AuthorizedAccount = Annotated[
    ActiveAccount,
    Depends(get_active_account),
]


@router.post("", response_model=CurriculumResponse, status_code=201)
def create(
    request: CurriculumCreate,
    session: DatabaseSession,
    account: AuthorizedAccount,
):
    """Create a draft curriculum."""
    return create_curriculum(
        session,
        account.account_id,
        request,
    )


@router.get("", response_model=CurriculumListResponse)
def list_owned_curricula(
    session: DatabaseSession,
    account: AuthorizedAccount,
    curriculum_status: Annotated[
        CurriculumStatus | None,
        Query(alias="status"),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """List accessible curricula."""
    curricula, total = list_curricula(
        session,
        account.account_id,
        curriculum_status,
        limit=limit,
        offset=offset,
    )

    return CurriculumListResponse(
        items=[CurriculumResponse.model_validate(curriculum) for curriculum in curricula],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{curriculum_id}", response_model=CurriculumResponse)
def retrieve(
    curriculum_id: UUID,
    session: DatabaseSession,
    account: AuthorizedAccount,
):
    """Retrieve an accessible curriculum."""
    try:
        return get_curriculum(
            session,
            account.account_id,
            curriculum_id,
        )

    except CurriculumNotFoundError as error:
        raise HTTPException(
            status_code=404,
            detail=str(error),
        ) from None


@router.patch("/{curriculum_id}", response_model=CurriculumResponse)
def update(
    curriculum_id: UUID,
    request: CurriculumUpdate,
    session: DatabaseSession,
    account: AuthorizedAccount,
):
    """Update draft curriculum metadata."""
    try:
        return update_curriculum(
            session,
            account.account_id,
            curriculum_id,
            request,
        )

    except CurriculumNotFoundError as error:
        raise HTTPException(
            status_code=404,
            detail=str(error),
        ) from None

    except (CurriculumStateError, CurriculumRevisionError) as error:
        raise HTTPException(
            status_code=409,
            detail=str(error),
        ) from None


@router.delete("/{curriculum_id}", status_code=204)
def delete(
    curriculum_id: UUID,
    session: DatabaseSession,
    account: AuthorizedAccount,
    expected_revision: Annotated[int, Query(ge=0)],
):
    """Delete an eligible draft curriculum."""
    try:
        delete_curriculum(
            session,
            account.account_id,
            curriculum_id,
            expected_revision,
        )

        return Response(status_code=204)

    except CurriculumNotFoundError as error:
        raise HTTPException(
            status_code=404,
            detail=str(error),
        ) from None

    except (CurriculumStateError, CurriculumRevisionError) as error:
        raise HTTPException(
            status_code=409,
            detail=str(error),
        ) from None
