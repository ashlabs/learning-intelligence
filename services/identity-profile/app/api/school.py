"""School-scoped workspace APIs."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from app.api.dependencies import get_active_account
from app.database.dependencies import get_database_session
from app.models.account import Account
from app.models.school import SchoolRole
from app.schemas.learner_access import LearnerAccessResponse
from app.schemas.learning_context import LearningContextResponse
from app.schemas.school import (
    ClassLearnerResponse,
    SchoolClassCreate,
    SchoolClassResponse,
    SchoolLearnerCreate,
    SchoolStaffResponse,
)
from app.services.school import (
    assign_class_teacher,
    create_school_class,
    list_class_learners,
    list_school_classes,
    list_school_staff,
)
from app.services.school_learning_context import resolve_class_context
from app.services.school_management import (
    create_enrolled_learner,
    enroll_school_learner,
    grant_school_teacher,
    list_school_learners,
    remove_class_enrollment,
    revoke_school_teacher,
)
from app.services.school_parent_access import (
    grant_school_parent_access,
    list_school_parent_access,
    revoke_school_parent_access,
)

router = APIRouter(prefix="/api/v1/schools", tags=["Schools"])
CurrentAccount = Annotated[Account, Depends(get_active_account)]
DatabaseSession = Annotated[Session, Depends(get_database_session)]


@router.get("/{school_id}/classes", response_model=list[SchoolClassResponse])
def get_classes(
    school_id: UUID, role: SchoolRole, account: CurrentAccount, session: DatabaseSession
):
    try:
        return list_school_classes(session, account, school_id, role)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.post("/{school_id}/classes", response_model=SchoolClassResponse, status_code=201)
def add_class(
    school_id: UUID, request: SchoolClassCreate, account: CurrentAccount, session: DatabaseSession
):
    try:
        return create_school_class(session, account, school_id, request.display_name)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.get("/{school_id}/staff", response_model=list[SchoolStaffResponse])
def get_staff(school_id: UUID, account: CurrentAccount, session: DatabaseSession):
    try:
        return list_school_staff(session, account, school_id)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.put("/{school_id}/classes/{class_id}/teachers/{membership_id}", status_code=204)
def assign_teacher(
    school_id: UUID,
    class_id: UUID,
    membership_id: UUID,
    account: CurrentAccount,
    session: DatabaseSession,
):
    try:
        assign_class_teacher(session, account, school_id, class_id, membership_id)
        return Response(status_code=204)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.get("/{school_id}/classes/{class_id}/learners", response_model=list[ClassLearnerResponse])
def get_class_roster(
    school_id: UUID,
    class_id: UUID,
    role: SchoolRole,
    account: CurrentAccount,
    session: DatabaseSession,
):
    try:
        return list_class_learners(session, account, school_id, class_id, role)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.get("/{school_id}/learners", response_model=list[ClassLearnerResponse])
def get_school_roster(school_id: UUID, account: CurrentAccount, session: DatabaseSession):
    try:
        return list_school_learners(session, account, school_id)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.post(
    "/{school_id}/classes/{class_id}/learners",
    response_model=ClassLearnerResponse,
    status_code=201,
)
def add_new_learner(
    school_id: UUID,
    class_id: UUID,
    request: SchoolLearnerCreate,
    account: CurrentAccount,
    session: DatabaseSession,
):
    try:
        return create_enrolled_learner(session, account, school_id, class_id, request)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.put("/{school_id}/classes/{class_id}/learners/{learner_id}", status_code=204)
def enroll_existing_learner(
    school_id: UUID,
    class_id: UUID,
    learner_id: UUID,
    account: CurrentAccount,
    session: DatabaseSession,
):
    try:
        enroll_school_learner(session, account, school_id, class_id, learner_id)
        return Response(status_code=204)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.delete("/{school_id}/classes/{class_id}/learners/{learner_id}", status_code=204)
def delete_enrollment(
    school_id: UUID,
    class_id: UUID,
    learner_id: UUID,
    account: CurrentAccount,
    session: DatabaseSession,
):
    try:
        remove_class_enrollment(session, account, school_id, class_id, learner_id)
        return Response(status_code=204)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.put("/{school_id}/staff/teachers/{account_id}", response_model=SchoolStaffResponse)
def grant_teacher(
    school_id: UUID, account_id: UUID, account: CurrentAccount, session: DatabaseSession
):
    try:
        return grant_school_teacher(session, account, school_id, account_id)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.delete("/{school_id}/staff/teachers/{account_id}", status_code=204)
def revoke_teacher(
    school_id: UUID, account_id: UUID, account: CurrentAccount, session: DatabaseSession
):
    try:
        revoke_school_teacher(session, account, school_id, account_id)
        return Response(status_code=204)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.get(
    "/{school_id}/classes/{class_id}/learners/{learner_id}/learning-context",
    response_model=LearningContextResponse | None,
)
def retrieve_class_context(
    school_id: UUID,
    class_id: UUID,
    learner_id: UUID,
    role: SchoolRole,
    account: CurrentAccount,
    session: DatabaseSession,
):
    try:
        return resolve_class_context(session, account, school_id, class_id, learner_id, role)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.put(
    "/{school_id}/classes/{class_id}/learners/{learner_id}/learning-context",
    response_model=LearningContextResponse,
)
def ensure_class_context(
    school_id: UUID,
    class_id: UUID,
    learner_id: UUID,
    role: SchoolRole,
    account: CurrentAccount,
    session: DatabaseSession,
):
    try:
        return resolve_class_context(
            session, account, school_id, class_id, learner_id, role, create=True
        )
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.get("/{school_id}/learners/{learner_id}/parents", response_model=list[LearnerAccessResponse])
def retrieve_parents(
    school_id: UUID, learner_id: UUID, account: CurrentAccount, session: DatabaseSession,
):
    try:
        return list_school_parent_access(session, account, school_id, learner_id)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.put(
    "/{school_id}/learners/{learner_id}/parents/{parent_account_id}",
    response_model=LearnerAccessResponse,
)
def link_parent(
    school_id: UUID, learner_id: UUID, parent_account_id: UUID,
    account: CurrentAccount, session: DatabaseSession,
):
    try:
        return grant_school_parent_access(session, account, school_id, learner_id, parent_account_id)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error


@router.delete("/{school_id}/learners/{learner_id}/parents/{parent_account_id}", status_code=204)
def unlink_parent(
    school_id: UUID, learner_id: UUID, parent_account_id: UUID,
    account: CurrentAccount, session: DatabaseSession,
):
    try:
        revoke_school_parent_access(session, account, school_id, learner_id, parent_account_id)
        return Response(status_code=204)
    except LookupError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
