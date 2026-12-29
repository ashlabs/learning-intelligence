"""School-scoped workspace APIs."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from app.api.dependencies import get_active_account
from app.database.dependencies import get_database_session
from app.models.account import Account
from app.models.school import SchoolRole
from app.schemas.school import (
    ClassLearnerResponse,
    SchoolClassCreate,
    SchoolClassResponse,
    SchoolStaffResponse,
)
from app.services.school import (
    assign_class_teacher,
    create_school_class,
    list_class_learners,
    list_school_classes,
    list_school_staff,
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
