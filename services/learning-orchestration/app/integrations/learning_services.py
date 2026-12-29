"""Delegated access to authoritative learning services."""

from typing import Literal
from uuid import UUID

import httpx2
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.core.config import IdentityProfileSettings, OrchestrationSettings
from app.integrations.identity_profile import (
    AccountAuthenticationError,
    ActiveAccount,
    IdentityProfileUnavailableError,
    LearnerContextAccessDeniedError,
    LearnerContextNotFoundError,
    require_student_access,
    resolve_learner_context,
)
from app.schemas.decision import (
    Difficulty,
    LearningObservation,
    LearningPace,
    LearningTarget,
    PresentationOutcome,
    SkillState,
)


class ActivityRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: UUID
    curriculum_revision: int = Field(ge=0)
    objective_id: UUID
    skill_id: UUID
    presentation_id: UUID | None = None
    allow_repeat: bool = False
    assessment_scope: Literal["topic", "unit"] = "topic"
    mode: Literal[
        "adaptive",
        "diagnostic",
        "manual_practice",
        "study",
        "scope_reassessment",
        "objective_reassessment",
    ] = "adaptive"
    requested_difficulty: Difficulty = "standard"


class GenerationContinuationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    curriculum_revision: int = Field(ge=0)
    objective_id: UUID
    skill_id: UUID
    difficulty: Difficulty
    activity_type: Literal["practice", "reassessment", "diagnostic"]
    allow_standard_fallback: bool = False
    previous_presentation_id: UUID | None = None


class GenerationJobReference(BaseModel):
    job_id: UUID
    curriculum_id: UUID
    curriculum_revision: int
    objective_id: UUID
    skill_id: UUID
    difficulty: Difficulty
    status: Literal["pending", "running", "succeeded", "failed"]
    result_item_id: UUID | None = None
    error_code: str | None = None


NO_MATCHING_QUESTION = "No suitable validated question available"


def call_service(
    url: str,
    access_token: str,
    payload: dict | None = None,
) -> dict:
    """Call an existing service using delegated authorization."""

    try:
        response = httpx2.request(
            "GET" if payload is None else "POST",
            url,
            json=payload,
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=OrchestrationSettings().timeout,
            follow_redirects=False,
            trust_env=False,
        )
    except httpx2.RequestError:
        raise HTTPException(503, "Learning service unavailable") from None

    # Keep this one trusted, exact inventory error separate from authorization
    # and stale-scope conflicts. Only this error permits on-demand generation.
    if response.status_code == 409 and url.endswith("/assessment-presentations"):
        try:
            detail = response.json()
        except ValueError:
            detail = None
        if isinstance(detail, dict) and detail.get("detail") == NO_MATCHING_QUESTION:
            raise HTTPException(409, NO_MATCHING_QUESTION)

    if response.status_code in {401, 403, 404, 409, 422}:
        raise HTTPException(
            response.status_code,
            "Learning service rejected the request",
        )

    if response.status_code not in {200, 201, 202}:
        raise HTTPException(503, "Learning service unavailable")

    try:
        data = response.json()
    except ValueError:
        raise HTTPException(503, "Invalid learning service response") from None

    if not isinstance(data, dict):
        raise HTTPException(503, "Invalid learning service response")

    return data


def authorize_participation(
    access_token: str,
    account: ActiveAccount,
    learner_id: UUID,
    context_id: UUID,
):
    settings = IdentityProfileSettings()

    try:
        context = resolve_learner_context(
            access_token,
            settings,
            learner_id,
            context_id,
        )

        require_student_access(
            access_token,
            settings,
            learner_id,
            account.account_id,
        )

    except AccountAuthenticationError:
        raise HTTPException(401, "Invalid access token") from None
    except LearnerContextAccessDeniedError:
        raise HTTPException(403, "Student access required") from None
    except LearnerContextNotFoundError:
        raise HTTPException(404, "Learner context not found") from None
    except IdentityProfileUnavailableError:
        raise HTTPException(503, "Learner authorization unavailable") from None

    if context.learner_status != "active" or context.context_status != "active":
        raise HTTPException(409, "Learner and context must be active")


def observe_learning(
    learner_id: UUID,
    context_id: UUID,
    association_id: UUID,
    request: ActivityRequest,
    access_token: str,
) -> LearningObservation:
    settings = OrchestrationSettings()

    scope_path = (
        f"/api/v1/learners/{learner_id}/contexts/{context_id}"
        f"/curriculum-associations/{association_id}"
    )

    associated = call_service(
        settings.curriculum_url + scope_path + "/published",
        access_token,
    )

    progress = call_service(
        f"{settings.learner_url}/api/v1/learners/{learner_id}"
        f"/curriculum-associations/{association_id}/progress"
        f"?context_id={context_id}",
        access_token,
    )

    try:
        published = associated["published"]
        curriculum = published["curriculum"]
        association = associated["association"]

        if (
            UUID(associated["learner_id"]) != learner_id
            or UUID(association["curriculum_association_id"]) != association_id
            or UUID(association["learning_context_id"]) != context_id
            or association["status"] != "active"
            or curriculum["status"] != "approved"
            or curriculum["draft_revision"] != request.curriculum_revision
            or UUID(association["curriculum_id"]) != UUID(curriculum["curriculum_id"])
            or UUID(progress["learner_id"]) != learner_id
            or UUID(progress["context_id"]) != context_id
            or UUID(progress["curriculum_association_id"]) != association_id
            or progress["curriculum_revision"] != request.curriculum_revision
            or UUID(progress["curriculum_id"]) != UUID(curriculum["curriculum_id"])
        ):
            raise HTTPException(409, "Learning scope or revision has changed")

        titles = {}
        scope_objectives = []

        for unit in published["structure"]["units"]:
            unit_objectives = []

            for topic in unit["topics"]:
                topic_objectives = []

                for objective in topic["objectives"]:
                    objective_id = UUID(objective["objective_id"])

                    titles[objective_id] = objective["title"]
                    topic_objectives.append(objective_id)

                unit_objectives.extend(topic_objectives)

                if (
                    request.objective_id in topic_objectives
                    and request.assessment_scope == "topic"
                ):
                    scope_objectives = topic_objectives

            if (
                request.objective_id in unit_objectives
                and request.assessment_scope == "unit"
            ):
                scope_objectives = unit_objectives

        targets = {}
        states = {}

        for objective in progress["objectives"]:
            objective_id = UUID(objective["objective_id"])

            for alignment in ("direct", "partial"):
                for mapping in objective[f"{alignment}_skill_progress"]:
                    target = LearningTarget.model_validate(
                        {
                            "objective_id": objective_id,
                            "skill_id": mapping["skill_id"],
                            "skill_code": mapping["skill_code"],
                            "title": titles[objective_id],
                            "alignment": alignment,
                        }
                    )

                    key = (target.objective_id, target.skill_id)

                    state = mapping["state"]

                    if state is not None and (
                        UUID(state["learner_id"]) != learner_id
                        or UUID(state["skill_id"]) != target.skill_id
                        or state["skill_code"] != target.skill_code
                    ):
                        raise ValueError("Inconsistent skill state")

                    targets[key] = target
                    states[key] = (
                        SkillState.model_validate(state) if state is not None else None
                    )

        key = (request.objective_id, request.skill_id)

        if key not in targets:
            raise HTTPException(409, "No approved assessment mapping")

        target = targets[key]
        state = states[key]

        prerequisite = None

        relationships = sorted(
            published["prerequisites"]["prerequisites"],
            key=lambda edge: edge["dependency_type"] != "required",
        )

        for edge in relationships:
            if UUID(edge["objective_id"]) != target.objective_id:
                continue

            for candidate_key, candidate in targets.items():
                candidate_state = states[candidate_key]

                if (
                    candidate.objective_id == UUID(edge["prerequisite_objective_id"])
                    and candidate.alignment == "direct"
                    and (
                        candidate_state is None
                        or candidate_state.criterion_attained_at is None
                    )
                ):
                    prerequisite = candidate
                    break

            if prerequisite is not None:
                break

        scope_targets = [
            candidate
            for objective_id in scope_objectives
            for candidate in targets.values()
            if candidate.objective_id == objective_id
            and candidate.alignment == "direct"
        ]

        if request.mode == "diagnostic":
            pace = LearningPace(status="not_applicable", reason="diagnostic_baseline")
        else:
            try:
                prediction = call_service(
                    f"{settings.learner_url}/api/v1/learners/{learner_id}"
                    f"/skills/{target.skill_code}/prediction",
                    access_token,
                )

                if prediction["skill_code"] != target.skill_code:
                    raise ValueError("Inconsistent prediction")

                pace = LearningPace.model_validate(prediction)

            except HTTPException as error:
                if error.status_code != 503:
                    raise

                pace = LearningPace(
                    status="unavailable",
                    reason="prediction_service_unavailable",
                )

        outcome = None

        if request.presentation_id is not None:
            result = call_service(
                settings.assessment_url
                + scope_path
                + f"/assessment-presentations/{request.presentation_id}/outcome",
                access_token,
            )

            presentation = result["presentation"]

            if (
                UUID(presentation["objective_id"]) != target.objective_id
                or UUID(presentation["skill_id"]) != target.skill_id
                or presentation["curriculum_revision"] != request.curriculum_revision
            ):
                raise HTTPException(409, "Presentation scope has changed")

            outcome = PresentationOutcome.model_validate(result["outcome"])

        return LearningObservation(
            curriculum_id=UUID(curriculum["curriculum_id"]),
            target=target,
            state=state,
            pace=pace,
            outcome=outcome,
            prerequisite=prerequisite,
            topic_targets=scope_targets,
        )

    except (KeyError, TypeError, ValueError):
        raise HTTPException(503, "Inconsistent learning service response") from None
