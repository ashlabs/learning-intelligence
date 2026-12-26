"""Authorized learner-facing assessment presentation endpoints."""

from contextlib import contextmanager
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_active_account, get_user_access_token
from app.database.dependencies import get_database_session
from app.integrations.assessment_context import resolve_presentation_context
from app.integrations.curriculum_intelligence import CurriculumIntegrationError
from app.integrations.identity_profile import ActiveAccount
from app.models.assessment_attempt import AssessmentAttempt
from app.models.tutoring_session import TutoringSession
from app.schemas.assessment_assistance import (
    AssistanceRequest,
    AssistanceResponse,
)
from app.schemas.assessment_attempt import (
    AssessmentAttemptRequest,
    AssessmentAttemptResponse,
)
from app.schemas.assessment_presentation import (
    AssessmentPresentationRequest,
    AssessmentPresentationResponse,
)
from app.schemas.assessment_tutoring import TutorRequest, TutorSessionResponse
from app.services.assessment_assistance import (
    get_assistance_history,
    request_assistance,
)
from app.services.assessment_attempt import submit_attempt
from app.services.assessment_evidence import synchronize_evidence
from app.services.assessment_presentation import (
    PresentationNotFoundError,
    PresentationUnavailableError,
    build_presentation_response,
    create_presentation,
    load_presentation,
)
from app.services.assessment_tutoring import request_tutoring

router = APIRouter(
    prefix=(
        "/api/v1/learners/{learner_id}/contexts/{context_id}"
        "/curriculum-associations/{association_id}"
        "/assessment-presentations"
    ),
    tags=["Assessment Presentations"],
)

DatabaseSession = Annotated[Session, Depends(get_database_session)]
AuthorizedAccount = Annotated[ActiveAccount, Depends(get_active_account)]
AccessToken = Annotated[str, Depends(get_user_access_token)]


@contextmanager
def presentation_errors():
    try:
        yield
    except CurriculumIntegrationError as error:
        raise HTTPException(error.status_code, detail=str(error)) from None
    except PresentationNotFoundError as error:
        raise HTTPException(404, detail=str(error)) from None
    except PresentationUnavailableError as error:
        raise HTTPException(409, detail=str(error)) from None


@router.post(
    "",
    response_model=AssessmentPresentationResponse,
    status_code=201,
)
def create(
    learner_id: UUID,
    context_id: UUID,
    association_id: UUID,
    request: AssessmentPresentationRequest,
    session: DatabaseSession,
    account: AuthorizedAccount,
    access_token: AccessToken,
):
    with presentation_errors():
        context = resolve_presentation_context(
            access_token,
            learner_id,
            context_id,
            association_id,
            request,
            student_account_id=account.account_id,
        )

        response = create_presentation(
            session,
            context,
            request,
            account.account_id,
        )

        session.commit()

        return response


@router.get(
    "/{presentation_id}",
    response_model=AssessmentPresentationResponse,
)
def retrieve(
    learner_id: UUID,
    context_id: UUID,
    association_id: UUID,
    presentation_id: UUID,
    session: DatabaseSession,
    account: AuthorizedAccount,
    access_token: AccessToken,
):
    with presentation_errors():
        presentation, item = load_presentation(
            session,
            presentation_id,
            learner_id,
            context_id,
            association_id,
            account.account_id,
        )

        request = AssessmentPresentationRequest(
            curriculum_revision=item.curriculum_revision,
            objective_id=item.objective_id,
            skill_id=item.skill_id,
            difficulty=item.difficulty,
            activity_type=presentation.activity_type,
        )

        context = resolve_presentation_context(
            access_token,
            learner_id,
            context_id,
            association_id,
            request,
        )

        return build_presentation_response(
            presentation,
            item,
            context.scope,
        )


@router.post(
    "/{presentation_id}/attempts",
    response_model=AssessmentAttemptResponse,
)
def submit(
    learner_id: UUID,
    context_id: UUID,
    association_id: UUID,
    presentation_id: UUID,
    request: AssessmentAttemptRequest,
    session: DatabaseSession,
    account: AuthorizedAccount,
    access_token: AccessToken,
):
    with presentation_errors():
        presentation, item = load_presentation(
            session,
            presentation_id,
            learner_id,
            context_id,
            association_id,
            account.account_id,
        )

        scope_request = AssessmentPresentationRequest(
            curriculum_revision=item.curriculum_revision,
            objective_id=item.objective_id,
            skill_id=item.skill_id,
            difficulty=item.difficulty,
            activity_type=presentation.activity_type,
        )

        context = resolve_presentation_context(
            access_token,
            learner_id,
            context_id,
            association_id,
            scope_request,
            student_account_id=account.account_id,
        )

        attempt = submit_attempt(
            session,
            presentation,
            item,
            context.scope,
            request,
        )

        return synchronize_evidence(
            session,
            attempt,
            item,
            access_token,
        )


def _authorize_assistance(
    session: Session,
    account: ActiveAccount,
    access_token: str,
    learner_id: UUID,
    context_id: UUID,
    association_id: UUID,
    presentation_id: UUID,
    *,
    student_only: bool = False,
):
    presentation, item = load_presentation(
        session,
        presentation_id,
        learner_id,
        context_id,
        association_id,
        account.account_id,
    )

    request = AssessmentPresentationRequest(
        curriculum_revision=item.curriculum_revision,
        objective_id=item.objective_id,
        skill_id=item.skill_id,
        difficulty=item.difficulty,
        activity_type=presentation.activity_type,
    )

    context = resolve_presentation_context(
        access_token,
        learner_id,
        context_id,
        association_id,
        request,
        student_account_id=account.account_id if student_only else None,
    )

    build_presentation_response(presentation, item, context.scope)

    return presentation, item, context.scope


@router.post(
    "/{presentation_id}/assistance",
    response_model=AssistanceResponse,
)
def assist(
    learner_id: UUID,
    context_id: UUID,
    association_id: UUID,
    presentation_id: UUID,
    request: AssistanceRequest,
    session: DatabaseSession,
    account: AuthorizedAccount,
    access_token: AccessToken,
):
    with presentation_errors():
        presentation, item, scope = _authorize_assistance(
            session,
            account,
            access_token,
            learner_id,
            context_id,
            association_id,
            presentation_id,
            student_only=True,
        )

        event = request_assistance(
            session,
            presentation,
            item,
            scope,
            request,
        )

        response = AssistanceResponse.model_validate(event)

        session.commit()

        return response


@router.get(
    "/{presentation_id}/assistance",
    response_model=list[AssistanceResponse],
)
def assistance_history(
    learner_id: UUID,
    context_id: UUID,
    association_id: UUID,
    presentation_id: UUID,
    session: DatabaseSession,
    account: AuthorizedAccount,
    access_token: AccessToken,
):
    with presentation_errors():
        presentation, _, _ = _authorize_assistance(
            session,
            account,
            access_token,
            learner_id,
            context_id,
            association_id,
            presentation_id,
        )

        return [
            AssistanceResponse.model_validate(event)
            for event in get_assistance_history(session, presentation)
        ]


@router.post(
    "/{presentation_id}/attempts/{attempt_id}/evidence",
    response_model=AssessmentAttemptResponse,
)
def retry_evidence(
    learner_id: UUID,
    context_id: UUID,
    association_id: UUID,
    presentation_id: UUID,
    attempt_id: UUID,
    session: DatabaseSession,
    account: AuthorizedAccount,
    access_token: AccessToken,
):
    with presentation_errors():
        presentation, item, _ = _authorize_assistance(
            session,
            account,
            access_token,
            learner_id,
            context_id,
            association_id,
            presentation_id,
            student_only=True,
        )

        attempt = session.get(
            AssessmentAttempt,
            attempt_id,
            populate_existing=True,
        )

        if (
            attempt is None
            or attempt.presentation_id != presentation.presentation_id
            or attempt.item_id != item.item_id
        ):
            raise PresentationNotFoundError("Assessment attempt not found")

        return synchronize_evidence(
            session,
            attempt,
            item,
            access_token,
        )


@router.post(
    "/{presentation_id}/tutor",
    response_model=TutorSessionResponse,
)
def tutor_turn(
    learner_id: UUID,
    context_id: UUID,
    association_id: UUID,
    presentation_id: UUID,
    request: TutorRequest,
    session: DatabaseSession,
    account: AuthorizedAccount,
    access_token: AccessToken,
):
    with presentation_errors():
        presentation, item, scope = _authorize_assistance(
            session,
            account,
            access_token,
            learner_id,
            context_id,
            association_id,
            presentation_id,
            student_only=True,
        )

        tutor = request_tutoring(session, presentation, item, scope, request)
        response = TutorSessionResponse.model_validate(tutor)

        session.commit()
        return response


@router.get(
    "/{presentation_id}/tutor",
    response_model=TutorSessionResponse,
)
def tutor_history(
    learner_id: UUID,
    context_id: UUID,
    association_id: UUID,
    presentation_id: UUID,
    session: DatabaseSession,
    account: AuthorizedAccount,
    access_token: AccessToken,
):
    with presentation_errors():
        presentation, _, _ = _authorize_assistance(
            session,
            account,
            access_token,
            learner_id,
            context_id,
            association_id,
            presentation_id,
        )

        tutor = session.get(TutoringSession, presentation.presentation_id)

        if tutor is None:
            raise PresentationNotFoundError("Tutoring session not found")

        return TutorSessionResponse.model_validate(tutor)


@router.get("/{presentation_id}/outcome")
def presentation_outcome(
    learner_id: UUID,
    context_id: UUID,
    association_id: UUID,
    presentation_id: UUID,
    session: DatabaseSession,
    account: AuthorizedAccount,
    access_token: AccessToken,
):
    with presentation_errors():
        presentation, item, scope = _authorize_assistance(
            session,
            account,
            access_token,
            learner_id,
            context_id,
            association_id,
            presentation_id,
        )

        attempts = list(
            session.scalars(
                select(AssessmentAttempt)
                .where(AssessmentAttempt.presentation_id == presentation_id)
                .order_by(
                    AssessmentAttempt.submitted_at.desc(),
                    AssessmentAttempt.assessment_attempt_id.desc(),
                )
            ).all()
        )

        latest = attempts[0] if attempts else None
        tutor = session.get(TutoringSession, presentation_id)

        return {
            "presentation": build_presentation_response(presentation, item, scope),
            "outcome": {
                "presentation_id": presentation_id,
                "status": presentation.status,
                "difficulty": item.difficulty,
                "last_grading_status": (latest.grading_status if latest else None),
                "last_is_correct": latest.is_correct if latest else None,
                "last_assistance_status": (latest.assistance_status if latest else None),
                "incorrect_count": sum(
                    attempt.grading_status == "verified" and attempt.is_correct is False
                    for attempt in attempts
                ),
                "pending_evidence_count": sum(
                    attempt.evidence_status == "pending" for attempt in attempts
                ),
                "tutor_status": tutor.status if tutor else None,
            },
        }
