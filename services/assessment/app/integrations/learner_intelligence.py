"""Trusted evidence submission to Learner Intelligence."""

from typing import Literal
from uuid import UUID

import httpx2
from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
)

from app.core.config import EvidenceSubmissionSettings
from app.models.assessment_attempt import AssistanceStatus
from app.models.assessment_presentation import ActivityType


class VerifiedSkillOutcome(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    skill_id: UUID
    is_correct: StrictBool


class LearningInteractionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    assessment_attempt_id: UUID
    learner_id: UUID
    context_id: UUID
    curriculum_association_id: UUID
    curriculum_id: UUID
    curriculum_revision: int = Field(ge=0, strict=True)
    objective_id: UUID
    item_id: UUID

    activity_type: ActivityType
    grading_verified: Literal[True]
    is_correct: StrictBool
    assistance_status: AssistanceStatus
    occurred_at: AwareDatetime

    skill_outcomes: tuple[VerifiedSkillOutcome, ...]


class LearningInteractionResponse(BaseModel):
    interaction_id: UUID
    assessment_attempt_id: UUID
    recorded_at: AwareDatetime
    attributed_skill_count: int = Field(ge=0, strict=True)


class ServiceAccessToken(BaseModel):
    access_token: str = Field(min_length=1)
    token_type: Literal["Bearer"]


class EvidenceSubmissionError(Exception):
    """Classified evidence submission failure."""

    def __init__(self, code: str, *, retryable: bool):
        super().__init__(code)
        self.code = code
        self.retryable = retryable


def obtain_service_token(settings: EvidenceSubmissionSettings) -> str:
    if settings.client_secret is None or not settings.client_secret.get_secret_value():
        raise EvidenceSubmissionError(
            "service_credentials_unavailable",
            retryable=True,
        )

    try:
        response = httpx2.post(
            settings.token_url,
            data={
                "grant_type": "client_credentials",
                "client_id": settings.client_id,
                "client_secret": settings.client_secret.get_secret_value(),
            },
            timeout=settings.timeout,
            follow_redirects=False,
            trust_env=False,
        )

        if response.status_code != 200:
            raise EvidenceSubmissionError(
                "service_authentication_failed",
                retryable=True,
            )

        return ServiceAccessToken.model_validate(response.json()).access_token

    except httpx2.RequestError, ValueError:
        raise EvidenceSubmissionError(
            "service_authentication_unavailable",
            retryable=True,
        ) from None


def submit_learning_interaction(
    request: LearningInteractionRequest,
    user_token: str,
    settings: EvidenceSubmissionSettings,
) -> LearningInteractionResponse:
    """Submit immutable verified outcomes using delegated authorization."""

    if not user_token:
        raise EvidenceSubmissionError(
            "delegated_authorization_required",
            retryable=True,
        )

    token = obtain_service_token(settings)

    try:
        response = httpx2.post(
            f"{settings.base_url.rstrip('/')}/api/v1/internal/learning-interactions",
            json=request.model_dump(mode="json"),
            headers={
                "Authorization": f"Bearer {token}",
                "X-Learner-Authorization": f"Bearer {user_token}",
            },
            timeout=settings.timeout,
            follow_redirects=False,
            trust_env=False,
        )

    except httpx2.RequestError:
        raise EvidenceSubmissionError(
            "learner_intelligence_unavailable",
            retryable=True,
        ) from None

    failures = {
        400: ("invalid_evidence", False),
        401: ("authorization_required", True),
        403: ("access_denied", False),
        404: ("scope_not_found", False),
        409: ("evidence_conflict", False),
        422: ("invalid_evidence", False),
    }

    if response.status_code in failures:
        code, retryable = failures[response.status_code]

        raise EvidenceSubmissionError(
            code,
            retryable=retryable,
        )

    if response.status_code != 200:
        raise EvidenceSubmissionError(
            "learner_intelligence_unavailable",
            retryable=True,
        )

    try:
        acknowledgment = LearningInteractionResponse.model_validate(response.json())

    except ValueError:
        raise EvidenceSubmissionError(
            "invalid_evidence_acknowledgment",
            retryable=True,
        ) from None

    if (
        acknowledgment.assessment_attempt_id != request.assessment_attempt_id
        or acknowledgment.attributed_skill_count > len(request.skill_outcomes)
    ):
        raise EvidenceSubmissionError(
            "inconsistent_evidence_acknowledgment",
            retryable=True,
        )

    return acknowledgment
