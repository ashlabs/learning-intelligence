"""Resolve the authorized learner assessment scope."""

from dataclasses import dataclass
from urllib.parse import urlencode
from uuid import UUID

import httpx2
from pydantic import BaseModel, ValidationError

from app.core.config import (
    CurriculumIntelligenceSettings,
    IdentityProfileSettings,
)
from app.integrations.curriculum_intelligence import (
    CurriculumIntegrationError,
    PublishedCurriculumReference,
    resolve_published_context,
)
from app.integrations.identity_profile import (
    AccountAuthenticationError,
    IdentityProfileUnavailableError,
    LearnerContextAccessDeniedError,
    LearnerContextNotFoundError,
    SchoolCheckScope,
    require_parent_access,
    require_student_access,
    resolve_learner_context,
    resolve_school_learner_context,
)
from app.schemas.assessment_presentation import AssessmentPresentationRequest
from app.services.item_admission import ResolvedAssessmentScope


class AssociationReference(BaseModel):
    curriculum_association_id: UUID
    curriculum_id: UUID
    learning_context_id: UUID
    status: str


class AssociatedCurriculum(BaseModel):
    learner_id: UUID
    association: AssociationReference
    published: PublishedCurriculumReference


@dataclass(frozen=True, slots=True)
class ResolvedPresentationContext:
    learner_id: UUID
    context_id: UUID
    association_id: UUID
    scope: ResolvedAssessmentScope


def resolve_associated_curriculum(
    access_token: str,
    learner_id: UUID,
    context_id: UUID,
    association_id: UUID,
    *,
    student_account_id: UUID | None = None,
    parent_account_id: UUID | None = None,
    school_scope: SchoolCheckScope | None = None,
) -> AssociatedCurriculum:
    """Authorize an active learner and associated published curriculum."""

    try:
        if parent_account_id is not None and (
            student_account_id is not None or school_scope is not None
        ):
            raise CurriculumIntegrationError(403, "Conflicting learner access scopes")
        if school_scope is not None:
            if student_account_id is not None:
                raise CurriculumIntegrationError(403, "Staff cannot participate as a student")
            context = resolve_school_learner_context(
                access_token, IdentityProfileSettings(), learner_id, context_id, school_scope,
            )
        else:
            context = resolve_learner_context(
                access_token, IdentityProfileSettings(), learner_id, context_id,
            )

        if student_account_id is not None:
            require_student_access(
                access_token,
                IdentityProfileSettings(),
                learner_id,
                student_account_id,
            )
        if parent_account_id is not None:
            require_parent_access(
                access_token,
                IdentityProfileSettings(),
                learner_id,
                parent_account_id,
            )

    except AccountAuthenticationError:
        raise CurriculumIntegrationError(401, "Invalid access token") from None
    except LearnerContextAccessDeniedError:
        raise CurriculumIntegrationError(403, "Learner access denied") from None
    except LearnerContextNotFoundError:
        raise CurriculumIntegrationError(404, "Learner context not found") from None
    except IdentityProfileUnavailableError:
        raise CurriculumIntegrationError(503, "Learner authorization unavailable") from None

    if context.learner_status != "active" or context.context_status != "active":
        raise CurriculumIntegrationError(409, "Learner and context must be active")

    settings = CurriculumIntelligenceSettings()

    url = (
        f"{settings.base_url.rstrip('/')}/api/v1"
        f"/learners/{learner_id}/contexts/{context_id}"
        f"/curriculum-associations/{association_id}/published"
    )

    if school_scope is not None:
        url += "?" + urlencode({
            "school_id": str(school_scope.school_id),
            "class_id": str(school_scope.class_id),
            "role": school_scope.role,
        })

    try:
        response = httpx2.get(
            url,
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=settings.timeout,
            follow_redirects=False,
            trust_env=False,
        )
    except httpx2.RequestError:
        raise CurriculumIntegrationError(503, "Curriculum Intelligence unavailable") from None

    if response.status_code in {401, 403, 404, 409}:
        raise CurriculumIntegrationError(
            response.status_code,
            "Curriculum association unavailable or inaccessible",
        )

    if response.status_code != 200:
        raise CurriculumIntegrationError(503, "Curriculum Intelligence unavailable")

    try:
        result = AssociatedCurriculum.model_validate(response.json())
    except ValidationError, ValueError:
        raise CurriculumIntegrationError(503, "Invalid curriculum association response") from None

    association = result.association

    if (
        result.learner_id != learner_id
        or association.learning_context_id != context_id
        or association.curriculum_association_id != association_id
        or association.curriculum_id != result.published.curriculum.curriculum_id
    ):
        raise CurriculumIntegrationError(503, "Inconsistent curriculum association")

    if association.status != "active":
        raise CurriculumIntegrationError(409, "Curriculum association must be active")

    return result


def resolve_presentation_context(
    access_token: str,
    learner_id: UUID,
    context_id: UUID,
    association_id: UUID,
    request: AssessmentPresentationRequest,
    *,
    student_account_id: UUID | None = None,
) -> ResolvedPresentationContext:
    """Authorize and resolve the current objective and skill mapping."""
    result = resolve_associated_curriculum(
        access_token,
        learner_id,
        context_id,
        association_id,
        student_account_id=student_account_id,
    )
    association = result.association

    resolved = resolve_published_context(
        result.published,
        curriculum_id=association.curriculum_id,
        curriculum_revision=request.curriculum_revision,
        objective_id=request.objective_id,
        skill_id=request.skill_id,
    )

    return ResolvedPresentationContext(
        learner_id=learner_id,
        context_id=context_id,
        association_id=association_id,
        scope=resolved.scope,
    )
