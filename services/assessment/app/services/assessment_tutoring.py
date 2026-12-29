"""Persisted, bounded Socratic tutoring conversations."""

from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.config import AssessmentGenerationSettings
from app.llm.ollama import OllamaProvider
from app.models.assessment_item import AssessmentItem
from app.models.assessment_presentation import (
    ActivityType,
    AssessmentPresentation,
    PresentationStatus,
)
from app.models.tutoring_session import TutoringSession
from app.schemas.assessment_tutoring import (
    TutorRequest,
    TutorTurn,
)
from app.services.assessment_presentation import (
    PresentationNotFoundError,
    PresentationUnavailableError,
    build_presentation_response,
    lock_learner,
)
from app.services.conversational_tutoring import (
    build_checkpoints,
    choose_guidance,
    evaluate_checkpoint,
)
from app.services.item_admission import (
    ResolvedAssessmentScope,
    load_item_candidate,
)

MAX_TURNS = 10


def request_tutoring(
    session: Session,
    presentation: AssessmentPresentation,
    item: AssessmentItem,
    scope: ResolvedAssessmentScope,
    request: TutorRequest,
) -> TutoringSession:
    lock_learner(session, presentation.learner_id)

    presentation = session.get(
        AssessmentPresentation,
        presentation.presentation_id,
        populate_existing=True,
        with_for_update=True,
    )

    if presentation is None:
        raise PresentationNotFoundError("Assessment presentation not found")

    build_presentation_response(presentation, item, scope)

    if presentation.activity_type == ActivityType.DIAGNOSTIC:
        raise PresentationUnavailableError("Diagnostic questions do not allow assistance")

    tutor = session.get(
        TutoringSession,
        presentation.presentation_id,
        populate_existing=True,
    )

    if tutor is not None:
        for previous in tutor.turns:
            if previous["request_id"] == str(request.request_id):
                if previous["learner_response"] != request.response:
                    raise PresentationUnavailableError("Conflicting tutoring request")
                return tutor

        if request.response is None:
            return tutor

    if presentation.status != PresentationStatus.ACTIVE:
        raise PresentationUnavailableError("Assessment presentation is completed")

    try:
        candidate = load_item_candidate(item)
        checkpoints = build_checkpoints(candidate.problem)
    except ValueError:
        raise PresentationUnavailableError("Conversational tutoring unavailable") from None

    if not checkpoints:
        raise PresentationUnavailableError("No tutoring checkpoints available")

    if tutor is None:
        if request.response is not None:
            raise PresentationUnavailableError("Start tutoring first")

        tutor = TutoringSession(
            presentation_id=presentation.presentation_id,
            status="active",
            step_index=0,
            missed_attempts=0,
            turns=[],
        )

        turn = TutorTurn(
            request_id=request.request_id,
            learner_response=None,
            evaluation=None,
            action="start",
            message="Let's work through this together.",
            question=checkpoints[0].question,
            decision_source="deterministic",
            created_at=datetime.now(UTC),
        )

        tutor.turns = [turn.model_dump(mode="json")]
        session.add(tutor)
        session.flush()

        return tutor

    if tutor.status != "active":
        raise PresentationUnavailableError("Tutoring is complete")

    if request.expected_turn != len(tutor.turns):
        raise PresentationUnavailableError("Conversation has changed. Resume tutoring.")

    assert request.response is not None

    checkpoint = checkpoints[tutor.step_index]

    evaluation = evaluate_checkpoint(
        checkpoint,
        request.response,
    )

    source = "deterministic"
    model = None

    if evaluation == "correct":
        action = "advance"
        message = "Correct! Let's move to the next step."

        tutor.step_index += 1
        tutor.missed_attempts = 0

    else:
        tutor.missed_attempts += 1

        settings = AssessmentGenerationSettings()

        provider = OllamaProvider(
            base_url=settings.base_url,
            model=settings.model,
            timeout_seconds=min(settings.timeout_seconds, 20),
            context_window=settings.context_window,
            thinking=False,
        )

        decision = choose_guidance(
            provider,
            checkpoint,
            request.response,
            evaluation,
            tutor.missed_attempts,
            tutor.turns,
        )

        action = decision.action
        source = decision.source
        model = decision.model

        if action == "clarify":
            message = (
                "Let's try that step again."
                if evaluation == "incorrect"
                else "I couldn't verify that response. Try a short answer."
            )

        elif action == "hint":
            message = (
                f"Not quite. {checkpoint.hint}" if evaluation == "incorrect" else checkpoint.hint
            )

        else:
            message = (
                f"The answer to this intermediate step is {checkpoint.expected}. {checkpoint.hint}"
            )

            tutor.step_index += 1
            tutor.missed_attempts = 0

    if tutor.step_index >= len(checkpoints) or len(tutor.turns) >= MAX_TURNS - 1:
        tutor.status = "ready_for_answer"
        question = None
        message += " Now try submitting your answer to the original question."

    else:
        question = checkpoints[tutor.step_index].question

    turn = TutorTurn(
        request_id=request.request_id,
        learner_response=request.response,
        evaluation=evaluation,
        action=action,
        message=message,
        question=question,
        decision_source=source,
        model=model,
        created_at=datetime.now(UTC),
    )

    tutor.turns = [*tutor.turns, turn.model_dump(mode="json")]

    session.flush()

    return tutor
