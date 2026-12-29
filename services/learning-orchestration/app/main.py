"""Learning Intelligence orchestration API."""

from typing import Annotated
from uuid import UUID

from fastapi import Depends, FastAPI, HTTPException
from pydantic import ValidationError

from app.api.dependencies import get_active_account, get_user_access_token
from app.core.config import OrchestrationSettings
from app.integrations.identity_profile import ActiveAccount
from app.integrations.learning_services import (
    NO_MATCHING_QUESTION,
    ActivityRequest,
    GenerationContinuationRequest,
    GenerationJobReference,
    authorize_participation,
    call_service,
    observe_learning,
)
from app.integrations.study_resources import discover_resources
from app.llm.ollama import OllamaProvider
from app.schemas.decision import LearningAction, LearningDecision
from app.services.decision_engine import build_candidates, choose_learning_action

PREFIX = (
    "/api/v1/learners/{learner_id}/contexts/{context_id}"
    "/curriculum-associations/{association_id}"
)


def assessment_presentation_path(
    settings: OrchestrationSettings,
    learner_id: UUID,
    context_id: UUID,
    association_id: UUID,
) -> str:
    return (
        f"{settings.assessment_url}/api/v1/learners/{learner_id}"
        f"/contexts/{context_id}/curriculum-associations/{association_id}"
        "/assessment-presentations"
    )


def parse_generation_job(data: dict) -> GenerationJobReference:
    try:
        return GenerationJobReference.model_validate(data)
    except ValidationError:
        raise HTTPException(503, "Invalid generation job response") from None


def standard_practice_fallback(
    job: GenerationJobReference,
    request: GenerationContinuationRequest,
    learner_id: UUID,
    context_id: UUID,
    association_id: UUID,
    access_token: str,
    settings: OrchestrationSettings,
) -> dict | None:
    """After exhausted advanced generation, permit one verified standard practice activity."""
    if (
        not request.allow_standard_fallback
        or request.activity_type != "practice"
        or job.difficulty != "advanced"
        or job.status != "failed"
        or job.error_code != "attempts_exhausted"
    ):
        return None

    # Recheck the current authoritative learning scope and policy; do not trust
    # the browser to determine which alternative difficulty is permitted.
    observation = observe_learning(
        learner_id,
        context_id,
        association_id,
        ActivityRequest(
            request_id=job.job_id,
            curriculum_revision=job.curriculum_revision,
            objective_id=job.objective_id,
            skill_id=job.skill_id,
            presentation_id=request.previous_presentation_id,
        ),
        access_token,
    )
    if observation.curriculum_id != job.curriculum_id:
        raise HTTPException(409, "Learning scope or revision has changed")

    if not any(
        candidate.action == "practice"
        and candidate.difficulty == "standard"
        and candidate.target.objective_id == job.objective_id
        and candidate.target.skill_id == job.skill_id
        for candidate in build_candidates(observation)
    ):
        return None

    fallback = {
        "from_difficulty": "advanced",
        "to_difficulty": "standard",
        "reason": "advanced_generation_attempts_exhausted",
        "generation_job_id": None,
    }
    presentation_request = {
        "curriculum_revision": job.curriculum_revision,
        "objective_id": str(job.objective_id),
        "skill_id": str(job.skill_id),
        "difficulty": "standard",
        "activity_type": "practice",
        "allow_repeat": False,
    }

    try:
        presentation = call_service(
            assessment_presentation_path(
                settings, learner_id, context_id, association_id
            ),
            access_token,
            presentation_request,
        )
    except HTTPException as error:
        if error.status_code != 409 or error.detail != NO_MATCHING_QUESTION:
            raise
    else:
        return {
            "execution_status": "completed",
            "message": (
                "Advanced generation exhausted its retries. "
                "Continuing with a fresh verified standard question."
            ),
            "presentation": presentation,
            "fallback": fallback,
        }

    # No suitable unseen standard question exists either. Schedule one
    # standard-generation job. The continuation cannot fall back again.
    generated = parse_generation_job(
        call_service(
            f"{settings.assessment_url}/api/v1/assessment-items/generate",
            access_token,
            {
                "curriculum_id": str(job.curriculum_id),
                "curriculum_revision": job.curriculum_revision,
                "objective_id": str(job.objective_id),
                "skill_id": str(job.skill_id),
                "difficulty": "standard",
                "question_type": "numeric",
            },
        )
    )
    if (
        generated.curriculum_id != job.curriculum_id
        or generated.curriculum_revision != job.curriculum_revision
        or generated.objective_id != job.objective_id
        or generated.skill_id != job.skill_id
        or generated.difficulty != "standard"
    ):
        raise HTTPException(503, "Fallback generation job scope mismatch")

    return {
        "execution_status": "generation_pending",
        "message": (
            "Advanced generation exhausted its retries. "
            "Generating and verifying a standard question instead."
        ),
        "presentation": None,
        "fallback": {**fallback, "generation_job_id": generated.job_id},
    }


def create_app() -> FastAPI:
    application = FastAPI(
        title="Learning Intelligence - Learning Orchestration",
        version="0.1.0",
    )

    @application.get("/health/live")
    @application.get("/health/ready")
    def health():
        return {"status": "ok", "service": "learning-orchestration"}

    @application.post(PREFIX + "/next-activity")
    def next_activity(
        learner_id: UUID,
        context_id: UUID,
        association_id: UUID,
        request: ActivityRequest,
        account: Annotated[ActiveAccount, Depends(get_active_account)],
        access_token: Annotated[str, Depends(get_user_access_token)],
    ):
        authorize_participation(
            access_token,
            account,
            learner_id,
            context_id,
        )

        if request.mode == "diagnostic" and request.presentation_id is not None:
            raise HTTPException(422, "Diagnostic questions require a fresh target request")

        observation = observe_learning(
            learner_id,
            context_id,
            association_id,
            request,
            access_token,
        )

        settings = OrchestrationSettings()

        provider = OllamaProvider(
            base_url=settings.ollama_url,
            model=settings.model,
            timeout_seconds=settings.model_timeout,
            thinking=False,
        )

        pending = (
            observation.outcome is not None
            and observation.outcome.pending_evidence_count > 0
        )

        if request.mode == "adaptive" or pending:
            decision = choose_learning_action(observation, provider)

        else:
            if request.mode == "diagnostic":
                action = LearningAction(
                    action_id="A1",
                    action="diagnostic",
                    target=observation.target,
                    difficulty="standard",
                    rationale="Check the selected mapped skill with one fresh standard question.",
                )

            elif request.mode == "study":
                action = LearningAction(
                    action_id="A1",
                    action="study_resources",
                    target=observation.target,
                    rationale="Learner requested supporting material.",
                )

            elif request.mode == "manual_practice":
                action = LearningAction(
                    action_id="A1",
                    action="practice",
                    target=observation.target,
                    difficulty=request.requested_difficulty,
                    rationale="Learner selected a practice difficulty.",
                )

            elif request.mode == "scope_reassessment":
                plan = observation.topic_targets

                if not plan:
                    raise HTTPException(409, "No supported objectives")

                action = LearningAction(
                    action_id="A1",
                    action="topic_reassessment",
                    target=plan[0],
                    difficulty="standard",
                    rationale="Learner requested assessment of the selected scope.",
                    assessment_plan=plan,
                )

            else:
                action = LearningAction(
                    action_id="A1",
                    action="reassessment",
                    target=observation.target,
                    difficulty="standard",
                    rationale="Reassess understanding using a new question.",
                )

            decision = LearningDecision(
                selected=action,
                candidates=[action],
                decision_source="deterministic",
                prediction_used=False,
            )

        selected = decision.selected

        assessment_path = assessment_presentation_path(
            settings, learner_id, context_id, association_id
        )

        presentation = None
        generation_job = None
        tutor = None
        resources = []
        execution_status = "completed"
        message = selected.rationale

        try:
            if selected.action in {
                "practice",
                "diagnostic",
                "prerequisite_practice",
                "reassessment",
                "topic_reassessment",
            }:
                reassessment = selected.action in {
                    "reassessment",
                    "topic_reassessment",
                }

                presentation_request = {
                    "curriculum_revision": request.curriculum_revision,
                    "objective_id": str(selected.target.objective_id),
                    "skill_id": str(selected.target.skill_id),
                    "difficulty": selected.difficulty,
                    "activity_type": (
                        "diagnostic" if selected.action == "diagnostic"
                        else "reassessment" if reassessment
                        else "practice"
                    ),
                    # Adaptive practice and reassessment always prefer fresh items.
                    # The explicit repeat option remains available for manual practice.
                    "allow_repeat": (
                        request.mode == "manual_practice"
                        and request.allow_repeat
                        and not reassessment
                    ),
                }

                try:
                    presentation = call_service(
                        assessment_path, access_token, presentation_request
                    )
                except HTTPException as error:
                    if error.status_code != 409 or error.detail != NO_MATCHING_QUESTION:
                        raise

                    try:
                        generation_job = parse_generation_job(
                            call_service(
                                f"{settings.assessment_url}/api/v1/assessment-items/generate",
                                access_token,
                                {
                                    "curriculum_id": str(observation.curriculum_id),
                                    "curriculum_revision": request.curriculum_revision,
                                    "objective_id": str(selected.target.objective_id),
                                    "skill_id": str(selected.target.skill_id),
                                    "difficulty": selected.difficulty,
                                    "question_type": "numeric",
                                },
                            )
                        )
                    except HTTPException as generation_error:
                        if generation_error.status_code != 403:
                            raise
                        execution_status = "unavailable"
                        message = (
                            "No fresh question is available. This account does not "
                            "have permission to generate questions for the curriculum."
                        )
                    else:
                        if (
                            generation_job.curriculum_id != observation.curriculum_id
                            or generation_job.curriculum_revision
                            != request.curriculum_revision
                            or generation_job.objective_id
                            != selected.target.objective_id
                            or generation_job.skill_id != selected.target.skill_id
                            or generation_job.difficulty != selected.difficulty
                        ):
                            raise HTTPException(503, "Generation job scope mismatch")

                        execution_status = "generation_pending"
                        message = (
                            "Generating and independently verifying a new question."
                        )

            elif selected.action == "tutoring":
                tutor = call_service(
                    assessment_path + f"/{request.presentation_id}/tutor",
                    access_token,
                    {"request_id": str(request.request_id)},
                )

            elif selected.action == "study_resources":
                resources = discover_resources(selected.target.skill_code)

                if not resources:
                    execution_status = "unavailable"
                    message = "No approved study resources were found."

            elif (
                selected.action == "synchronize_evidence"
                or selected.action == "continue_question"
            ):
                execution_status = "requires_learner_action"

        except HTTPException as error:
            if error.status_code != 409:
                raise

            execution_status = "unavailable"
            message = (
                "The selected activity is currently unavailable. "
                "A matching validated question or current scope may be missing."
            )

        return {
            "request_id": request.request_id,
            "observation": observation,
            "decision": decision,
            "execution_status": execution_status,
            "message": message,
            "presentation": presentation,
            "generation_job_id": generation_job.job_id if generation_job else None,
            "tutor": tutor,
            "resources": resources,
        }

    @application.post(PREFIX + "/generated-activity/{job_id}")
    def generated_activity(
        learner_id: UUID,
        context_id: UUID,
        association_id: UUID,
        job_id: UUID,
        request: GenerationContinuationRequest,
        account: Annotated[ActiveAccount, Depends(get_active_account)],
        access_token: Annotated[str, Depends(get_user_access_token)],
    ):
        """Complete a scheduled activity without asking the model to decide again."""
        authorize_participation(access_token, account, learner_id, context_id)
        settings = OrchestrationSettings()

        # The existing Assessment endpoint rechecks job ownership and curriculum
        # authoring authorization. It never exposes the generated answer.
        job = parse_generation_job(
            call_service(
                f"{settings.assessment_url}/api/v1/generation-jobs/{job_id}",
                access_token,
            )
        )
        if (
            job.job_id != job_id
            or job.curriculum_revision != request.curriculum_revision
            or job.objective_id != request.objective_id
            or job.skill_id != request.skill_id
            or job.difficulty != request.difficulty
        ):
            raise HTTPException(409, "Generation continuation scope mismatch")

        if job.status in {"pending", "running"}:
            return {
                "execution_status": "generation_pending",
                "message": "Generating and independently verifying a new question.",
                "presentation": None,
            }

        if job.status == "failed":
            fallback = standard_practice_fallback(
                job,
                request,
                learner_id,
                context_id,
                association_id,
                access_token,
                settings,
            )
            if fallback is not None:
                return fallback

            return {
                "execution_status": "unavailable",
                "message": (
                    "Generation did not produce a suitable verified question. "
                    "Try another activity or request tutoring."
                ),
                "presentation": None,
            }

        if job.result_item_id is None:
            raise HTTPException(503, "Completed generation has no result")

        # Verify the existing learner association still points to the same
        # published curriculum before asking Assessment to present an unseen item.
        associated = call_service(
            f"{settings.curriculum_url}/api/v1/learners/{learner_id}"
            f"/contexts/{context_id}/curriculum-associations/{association_id}/published",
            access_token,
        )
        try:
            curriculum = associated["published"]["curriculum"]
            association = associated["association"]
            matches = (
                UUID(associated["learner_id"]) == learner_id
                and UUID(association["curriculum_association_id"]) == association_id
                and UUID(association["learning_context_id"]) == context_id
                and association["status"] == "active"
                and UUID(association["curriculum_id"]) == job.curriculum_id
                and UUID(curriculum["curriculum_id"]) == job.curriculum_id
                and curriculum["status"] == "approved"
                and curriculum["draft_revision"] == job.curriculum_revision
            )
        except (KeyError, TypeError, ValueError):
            raise HTTPException(503, "Invalid current curriculum association") from None

        if not matches:
            raise HTTPException(409, "Learning scope or revision has changed")

        try:
            presentation = call_service(
                assessment_presentation_path(
                    settings, learner_id, context_id, association_id
                ),
                access_token,
                {
                    "curriculum_revision": job.curriculum_revision,
                    "objective_id": str(job.objective_id),
                    "skill_id": str(job.skill_id),
                    "difficulty": job.difficulty,
                    "activity_type": request.activity_type,
                    "allow_repeat": False,
                },
            )
        except HTTPException as error:
            if error.status_code != 409 or error.detail != NO_MATCHING_QUESTION:
                raise
            return {
                "execution_status": "unavailable",
                "message": "No fresh verified question is available after generation.",
                "presentation": None,
            }

        return {
            "execution_status": "completed",
            "message": "Question generation succeeded. Your next verified question is ready.",
            "presentation": presentation,
        }

    return application
