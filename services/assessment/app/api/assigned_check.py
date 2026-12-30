"""Explicit school-scoped assessment assignments and authoritative formative results."""

from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select

from app.api.assessment_presentation import AccessToken, AuthorizedAccount, DatabaseSession, presentation_errors
from app.integrations.assessment_context import resolve_associated_curriculum
from app.integrations.identity_profile import SchoolCheckScope
from app.models.assigned_check import AssignedCheck
from app.schemas.assigned_check import AssignedCheckResponse, AssignCheckRequest
from app.services.assessment_presentation import lock_learner
from app.services.assigned_check import select_check_targets, summarize_check
from app.services.lifecycle import scope_has_been_deleted

router = APIRouter(
    prefix="/api/v1/learners/{learner_id}/contexts/{context_id}/curriculum-associations/{association_id}",
    tags=["Assigned Checks"],
)


def school_scope(
    school_id: UUID, class_id: UUID, role: Literal["teacher", "administrator"],
) -> SchoolCheckScope:
    return SchoolCheckScope(school_id, class_id, role)


StaffScope = Annotated[SchoolCheckScope, Depends(school_scope)]


def scoped_checks(learner_id: UUID, context_id: UUID, association_id: UUID):
    return select(AssignedCheck).where(
        AssignedCheck.learner_id == learner_id,
        AssignedCheck.context_id == context_id,
        AssignedCheck.curriculum_association_id == association_id,
    )


def authorize(
    session, access_token, learner_id, context_id, association_id,
    *, scope=None, student_account_id=None, parent_account_id=None,
):
    with presentation_errors():
        associated = resolve_associated_curriculum(
            access_token, learner_id, context_id, association_id,
            student_account_id=student_account_id, parent_account_id=parent_account_id, school_scope=scope,
        )
    if scope_has_been_deleted(session, learner_id, context_id):
        raise HTTPException(404, "Learning scope not found")
    return associated


@router.get("/school-checks", response_model=list[AssignedCheckResponse])
def list_school_checks(
    learner_id: UUID, context_id: UUID, association_id: UUID,
    scope: StaffScope, session: DatabaseSession, account: AuthorizedAccount, access_token: AccessToken,
):
    associated = authorize(session, access_token, learner_id, context_id, association_id, scope=scope)
    checks = session.scalars(
        scoped_checks(learner_id, context_id, association_id).where(
            AssignedCheck.school_id == scope.school_id, AssignedCheck.class_id == scope.class_id,
        ).order_by(AssignedCheck.assigned_at.desc()).limit(20)
    )
    return [summarize_check(session, check, associated.published.curriculum.draft_revision) for check in checks]


@router.post("/school-checks", response_model=AssignedCheckResponse, status_code=201)
def assign_check(
    learner_id: UUID, context_id: UUID, association_id: UUID,
    request: AssignCheckRequest, scope: StaffScope, session: DatabaseSession,
    account: AuthorizedAccount, access_token: AccessToken,
):
    associated = authorize(session, access_token, learner_id, context_id, association_id, scope=scope)
    revision = associated.published.curriculum.draft_revision
    if revision != request.curriculum_revision:
        raise HTTPException(409, "Curriculum revision has changed")
    lock_learner(session, learner_id)
    if scope_has_been_deleted(session, learner_id, context_id):
        raise HTTPException(404, "Learning scope not found")
    existing = session.scalar(
        scoped_checks(learner_id, context_id, association_id).where(AssignedCheck.closed_at.is_(None))
    )
    if existing is not None:
        raise HTTPException(409, "Close the existing assigned check before assigning another")
    with presentation_errors():
        targets = select_check_targets(associated.published)
    check = AssignedCheck(
        learner_id=learner_id, context_id=context_id, curriculum_association_id=association_id,
        curriculum_id=associated.association.curriculum_id, school_id=scope.school_id,
        class_id=scope.class_id, assigned_by_account_id=account.account_id,
        curriculum_revision=revision, title=request.title, assigned_at=datetime.now(UTC),
        targets=[target.model_dump(mode="json") for target in targets],
    )
    session.add(check)
    session.flush()
    response = summarize_check(session, check, revision)
    session.commit()
    return response


@router.post("/school-checks/{check_id}/close", response_model=AssignedCheckResponse)
def close_check(
    learner_id: UUID, context_id: UUID, association_id: UUID, check_id: UUID,
    scope: StaffScope, session: DatabaseSession, account: AuthorizedAccount, access_token: AccessToken,
):
    associated = authorize(session, access_token, learner_id, context_id, association_id, scope=scope)
    lock_learner(session, learner_id)
    check = session.scalar(scoped_checks(learner_id, context_id, association_id).where(
        AssignedCheck.check_id == check_id, AssignedCheck.school_id == scope.school_id,
        AssignedCheck.class_id == scope.class_id,
    ))
    if check is None:
        raise HTTPException(404, "Assigned check not found")
    if check.closed_at is None:
        check.closed_at = datetime.now(UTC)
        session.flush()
    response = summarize_check(session, check, associated.published.curriculum.draft_revision)
    session.commit()
    return response


@router.get("/assigned-checks", response_model=list[AssignedCheckResponse])
def list_student_checks(
    learner_id: UUID, context_id: UUID, association_id: UUID,
    session: DatabaseSession, account: AuthorizedAccount, access_token: AccessToken,
):
    associated = authorize(
        session, access_token, learner_id, context_id, association_id,
        student_account_id=account.account_id,
    )
    checks = session.scalars(
        scoped_checks(learner_id, context_id, association_id)
        .order_by(AssignedCheck.assigned_at.desc()).limit(20)
    )
    return [summarize_check(session, check, associated.published.curriculum.draft_revision) for check in checks]


@router.get("/parent-checks", response_model=list[AssignedCheckResponse])
def list_parent_checks(
    learner_id: UUID, context_id: UUID, association_id: UUID,
    session: DatabaseSession, account: AuthorizedAccount, access_token: AccessToken,
):
    """Read the linked learner's formative results without participation privileges."""
    associated = authorize(
        session, access_token, learner_id, context_id, association_id,
        parent_account_id=account.account_id,
    )
    checks = session.scalars(
        scoped_checks(learner_id, context_id, association_id)
        .order_by(AssignedCheck.assigned_at.desc()).limit(20)
    )
    return [summarize_check(session, check, associated.published.curriculum.draft_revision) for check in checks]
