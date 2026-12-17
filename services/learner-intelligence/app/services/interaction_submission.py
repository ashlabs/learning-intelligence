"""Validate trusted assessment submissions before persistence."""

from app.core.config import (
    CurriculumIntelligenceSettings,
    IdentityProfileSettings,
)
from app.integrations.curriculum_intelligence import (
    CurriculumIntegrationError,
    resolve_associated_curriculum,
)
from app.integrations.identity_profile import (
    AccountAuthenticationError,
    AccountInactiveError,
    AccountNotInitializedError,
    IdentityProfileUnavailableError,
    LearnerContextAccessDeniedError,
    LearnerContextNotFoundError,
    resolve_active_account,
    resolve_learner_context,
)
from app.schemas.learning_interaction import LearningInteractionRequest
from app.services.learning_interaction import (
    SkillAttribution,
    VerifiedInteraction,
)
from app.services.skill_attribution import (
    PublishedSkillMapping,
    VerifiedSkillOutcome,
    attribute_skill_evidence,
)


class InteractionSubmissionError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code


def prepare_verified_interaction(
    request: LearningInteractionRequest,
    user_token: str,
) -> tuple[VerifiedInteraction, tuple[SkillAttribution, ...]]:
    identity_settings = IdentityProfileSettings()

    try:
        resolve_active_account(user_token, identity_settings)

        context = resolve_learner_context(
            user_token,
            identity_settings,
            request.learner_id,
            request.context_id,
        )

    except AccountAuthenticationError:
        raise InteractionSubmissionError(401, "Invalid delegated user access token") from None

    except AccountInactiveError, LearnerContextAccessDeniedError:
        raise InteractionSubmissionError(403, "Learner access denied") from None

    except AccountNotInitializedError, LearnerContextNotFoundError:
        raise InteractionSubmissionError(404, "Account or learner context not found") from None

    except IdentityProfileUnavailableError:
        raise InteractionSubmissionError(503, "Learner authorization unavailable") from None

    if context.learner_status != "active" or context.context_status != "active":
        raise InteractionSubmissionError(409, "Learner and context must be active")

    try:
        associated = resolve_associated_curriculum(
            user_token,
            CurriculumIntelligenceSettings(),
            request.learner_id,
            request.context_id,
            request.curriculum_association_id,
        )
    except CurriculumIntegrationError as exc:
        raise InteractionSubmissionError(exc.status_code, str(exc)) from None

    curriculum = associated.published.curriculum

    if associated.association.status != "active" or curriculum.status != "approved":
        raise InteractionSubmissionError(409, "Curriculum association or curriculum is not active")

    if (
        curriculum.curriculum_id != request.curriculum_id
        or curriculum.draft_revision != request.curriculum_revision
    ):
        raise InteractionSubmissionError(409, "Published curriculum revision mismatch")

    objectives = [
        objective
        for objective in associated.published.skill_mappings.objectives
        if objective.objective_id == request.objective_id
    ]

    if not objectives:
        raise InteractionSubmissionError(422, "Objective not found in published curriculum")

    if len(objectives) != 1:
        raise InteractionSubmissionError(503, "Inconsistent published objective definitions")

    objective = objectives[0]

    outcomes = [
        VerifiedSkillOutcome(
            skill_id=outcome.skill_id,
            is_correct=outcome.is_correct,
        )
        for outcome in request.skill_outcomes
    ]

    if len({outcome.skill_id for outcome in outcomes}) != len(outcomes):
        raise InteractionSubmissionError(422, "Duplicate verified skill outcome")

    mappings = [PublishedSkillMapping(**mapping.model_dump()) for mapping in objective.mappings]

    try:
        attributions = attribute_skill_evidence(
            objective.resolution_status,
            mappings,
            outcomes,
        )
    except ValueError:
        raise InteractionSubmissionError(503, "Inconsistent published skill mappings") from None

    submission = VerifiedInteraction(
        **request.model_dump(exclude={"grading_verified", "skill_outcomes"})
    )

    return submission, attributions
