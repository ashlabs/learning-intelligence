"""Curriculum association API endpoints."""

from contextlib import contextmanager
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.dependencies import get_active_account, get_verified_learner_context
from app.database.dependencies import get_database_session
from app.integrations.identity_profile import ActiveAccount, VerifiedLearnerContext
from app.schemas.curriculum_association import (
    AssociatedPublishedCurriculumResponse,
    CurriculumAssociationCreate,
    CurriculumAssociationResponse,
    CurriculumMilestoneUpdate,
)
from app.services.curriculum import CurriculumNotFoundError, CurriculumStateError
from app.services.curriculum_association import (
    CurriculumAssociationNotFoundError,
    CurriculumMilestoneValidationError,
    create_association,
    get_associated_published_curriculum,
    get_association,
    list_associations,
    update_unit_milestones,
)

router = APIRouter(
    prefix=("/api/v1/learners/{learner_id}/contexts/{context_id}/curriculum-associations"),
    tags=["Curriculum Associations"],
)

DatabaseSession = Annotated[Session, Depends(get_database_session)]
AuthorizedAccount = Annotated[ActiveAccount, Depends(get_active_account)]
AuthorizedContext = Annotated[VerifiedLearnerContext, Depends(get_verified_learner_context)]


@contextmanager
def association_errors():
    try:
        yield
    except (CurriculumNotFoundError, CurriculumAssociationNotFoundError) as error:
        raise HTTPException(status_code=404, detail=str(error)) from None
    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error)) from None
    except CurriculumMilestoneValidationError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except CurriculumStateError as error:
        raise HTTPException(status_code=409, detail=str(error)) from None


@router.post("", response_model=CurriculumAssociationResponse, status_code=201)
def create(
    request: CurriculumAssociationCreate,
    session: DatabaseSession,
    account: AuthorizedAccount,
    context: AuthorizedContext,
):
    with association_errors():
        return create_association(session, account.account_id, context, request)


@router.get("", response_model=list[CurriculumAssociationResponse])
def retrieve_all(session: DatabaseSession, context: AuthorizedContext):
    return list_associations(session, context)


@router.get("/{association_id}", response_model=CurriculumAssociationResponse)
def retrieve(
    association_id: UUID,
    session: DatabaseSession,
    context: AuthorizedContext,
):
    with association_errors():
        return get_association(session, context, association_id)


@router.get(
    "/{association_id}/published",
    response_model=AssociatedPublishedCurriculumResponse,
)
def retrieve_published(
    association_id: UUID,
    session: DatabaseSession,
    context: AuthorizedContext,
):
    with association_errors():
        return get_associated_published_curriculum(session, context, association_id)


@router.patch("/{association_id}/milestones", response_model=CurriculumAssociationResponse)
def update_milestones(
    association_id: UUID,
    request: CurriculumMilestoneUpdate,
    session: DatabaseSession,
    context: AuthorizedContext,
):
    with association_errors():
        return update_unit_milestones(session, context, association_id, request)
