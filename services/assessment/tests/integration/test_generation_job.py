import json
from datetime import UTC, datetime
from unittest.mock import Mock
from uuid import uuid4

import pytest
from sqlalchemy.exc import IntegrityError

from app.core.config import AssessmentGenerationSettings
from app.llm.provider import (
    GenerationResult,
    LLMOutputError,
    LLMProviderError,
)
from app.models.assessment_item import AssessmentItem, ItemOrigin, ItemStatus
from app.models.generation_job import GenerationJobStatus
from app.schemas.question_generation import (
    AssessmentGenerationRequest,
    NumericArithmeticProposal,
    QuestionGenerationSnapshot,
)
from app.services.generation_job import (
    GenerationJobNotFoundError,
    get_owned_generation_job,
    schedule_generation_job,
)
from app.services.generation_processing import (
    GenerationProcessingResult,
    process_next_generation,
    recover_interrupted_generation_jobs,
)


@pytest.fixture
def snapshot():
    return QuestionGenerationSnapshot(
        request=AssessmentGenerationRequest(
            curriculum_id=uuid4(),
            curriculum_revision=15,
            objective_id=uuid4(),
            skill_id=uuid4(),
            difficulty="foundational",
            question_type="numeric",
        ),
        subject="Mathematics",
        skill_code="MATH-003",
        alignment_type="direct",
        objective_title="Integer addition",
        objective_description="Add integers accurately.",
        success_criteria=("Calculate sums.",),
        excerpts=(),
    )


def schedule(session, snapshot, account_id=None):
    return schedule_generation_job(
        session,
        account_id or uuid4(),
        snapshot,
        AssessmentGenerationSettings(),
    )


def test_job_persistence(database_session, snapshot):
    job = schedule(database_session, snapshot)

    assert job.job_id is not None
    assert job.status == GenerationJobStatus.PENDING
    assert job.attempt_count == 0
    assert job.max_attempts == 3
    assert job.result_item_id is None
    assert job.completed_at is None
    assert job.attempt_diagnostics == []

    restored = QuestionGenerationSnapshot.model_validate(job.input_snapshot)

    assert restored == snapshot
    assert "base_url" not in job.generation_config


def test_active_job_reused(database_session, snapshot):
    account_id = uuid4()

    first = schedule(database_session, snapshot, account_id)
    second = schedule(database_session, snapshot, account_id)

    assert first.job_id == second.job_id


def test_different_difficulty(database_session, snapshot):
    account_id = uuid4()

    first = schedule(database_session, snapshot, account_id)

    updated = snapshot.model_copy(
        update={
            "request": snapshot.request.model_copy(
                update={
                    "difficulty": type(snapshot.request.difficulty).STANDARD,
                }
            )
        }
    )

    second = schedule(database_session, updated, account_id)

    assert first.job_id != second.job_id


def test_failed_job_can_be_regenerated(database_session, snapshot):
    account_id = uuid4()
    first = schedule(database_session, snapshot, account_id)

    first.status = GenerationJobStatus.FAILED
    first.started_at = datetime.now(UTC)
    first.completed_at = datetime.now(UTC)
    first.attempt_count = 1
    first.error_code = "generation_failed"

    database_session.flush()

    second = schedule(database_session, snapshot, account_id)

    assert first.job_id != second.job_id
    assert second.status == GenerationJobStatus.PENDING


def test_owned_job_retrieval(database_session, snapshot):
    account_id = uuid4()
    job = schedule(database_session, snapshot, account_id)

    result = get_owned_generation_job(
        database_session,
        account_id,
        job.job_id,
    )

    assert result.job_id == job.job_id


def test_other_account_denied(database_session, snapshot):
    job = schedule(database_session, snapshot)

    with pytest.raises(GenerationJobNotFoundError):
        get_owned_generation_job(
            database_session,
            uuid4(),
            job.job_id,
        )


def test_attempt_budget_constraint(database_session, snapshot):
    job = schedule(database_session, snapshot)
    job.attempt_count = job.max_attempts + 1

    with pytest.raises(IntegrityError):
        database_session.flush()


def test_success_requires_result(database_session, snapshot):
    job = schedule(database_session, snapshot)

    job.status = GenerationJobStatus.SUCCEEDED
    job.started_at = datetime.now(UTC)
    job.completed_at = datetime.now(UTC)

    with pytest.raises(IntegrityError):
        database_session.flush()


def proposal(expression="4+3", answer="7"):
    return GenerationResult(
        output=NumericArithmeticProposal.model_validate(
            {
                "problem": {
                    "problem_type": "arithmetic",
                    "expression": expression,
                },
                "proposed_answer": answer,
                "target_concept": "Integer addition",
                "source_aliases": [],
            }
        ),
        model="test-model",
        input_tokens=100,
        output_tokens=50,
        elapsed_seconds=0.1,
        completion_reason="stop",
    )


def process(session, provider):
    return process_next_generation(
        session,
        AssessmentGenerationSettings(),
        provider_factory=lambda settings: provider,
    )


def test_successful_generation(database_session, snapshot):
    job = schedule(database_session, snapshot)
    provider = Mock()

    def generate(request):
        assert not database_session.in_transaction()
        return proposal()

    provider.generate.side_effect = generate

    result = process(database_session, provider)

    assert result == GenerationProcessingResult.SUCCEEDED
    assert job.status == GenerationJobStatus.SUCCEEDED
    assert job.attempt_count == 1

    item = database_session.get(
        AssessmentItem,
        job.result_item_id,
    )

    assert item.origin == ItemOrigin.AI_GENERATED
    assert item.status == ItemStatus.VALIDATED
    assert item.generation_metadata["job_id"] == str(job.job_id)


def test_incorrect_model_answer_replaced(database_session, snapshot):
    job = schedule(database_session, snapshot)

    provider = Mock()
    provider.generate.return_value = proposal(answer="99")

    result = process(database_session, provider)

    assert result == GenerationProcessingResult.SUCCEEDED
    assert job.attempt_count == 1
    diagnostic = job.attempt_diagnostics[0]
    assert diagnostic["status"] == "validated"
    assert diagnostic["generation"]["answer_key_source"] == "deterministic_solver"
    assert diagnostic["generation"]["model_answer_evaluation"] == "incorrect_value"
    item = database_session.get(AssessmentItem, job.result_item_id)
    assert item.answer_specification["proposed_answer"]["value"] == "7"


def test_duplicate_candidate_corrected(database_session, snapshot):
    first = schedule(database_session, snapshot)

    provider = Mock()
    provider.generate.return_value = proposal()

    assert process(database_session, provider) == (GenerationProcessingResult.SUCCEEDED)

    second = schedule(
        database_session,
        snapshot,
        first.requested_by_account_id,
    )

    provider.generate.side_effect = [
        proposal("3+4", "7"),
        proposal("5+6", "11"),
    ]

    assert process(database_session, provider) == (GenerationProcessingResult.SUCCEEDED)

    assert second.attempt_count == 2
    assert second.attempt_diagnostics[0]["reason"] == "duplicate_problem"
    initial_prompt = json.loads(provider.generate.call_args_list[-2].args[0].user_prompt)
    corrective_prompt = json.loads(provider.generate.call_args_list[-1].args[0].user_prompt)
    assert {"problem_type": "arithmetic", "expression": "4+3"} in initial_prompt["avoid_problems"]
    assert {"problem_type": "arithmetic", "expression": "3+4"} in corrective_prompt[
        "avoid_problems"
    ]


def test_invalid_model_output_retried(database_session, snapshot):
    job = schedule(database_session, snapshot)

    provider = Mock()
    provider.generate.side_effect = [
        LLMOutputError("Invalid output"),
        proposal(),
    ]

    result = process(database_session, provider)

    assert result == GenerationProcessingResult.SUCCEEDED
    assert job.attempt_count == 2
    assert job.attempt_diagnostics[0]["reason"] == "invalid_model_output"
    assert job.attempt_diagnostics[0]["detail"] == "Invalid output"


def test_provider_unavailable(database_session, snapshot):
    job = schedule(database_session, snapshot)

    provider = Mock()
    provider.generate.side_effect = LLMProviderError("Unavailable")

    result = process(database_session, provider)

    assert result == GenerationProcessingResult.FAILED
    assert job.status == GenerationJobStatus.FAILED
    assert job.error_code == "provider_unavailable"
    assert job.attempt_count == 1


def test_attempts_exhausted(database_session, snapshot):
    job = schedule(database_session, snapshot)

    provider = Mock()
    provider.generate.return_value = proposal(expression="4-(-3)", answer="7")

    result = process(database_session, provider)

    assert result == GenerationProcessingResult.FAILED
    assert job.attempt_count == 3
    assert job.error_code == "attempts_exhausted"
    assert job.result_item_id is None

    assert all(attempt["status"] == "rejected" for attempt in job.attempt_diagnostics)


def test_interrupted_job_recovery(database_session, snapshot):
    job = schedule(database_session, snapshot)

    job.status = GenerationJobStatus.RUNNING
    job.started_at = datetime.now(UTC)
    job.attempt_count = 1

    database_session.flush()

    recover_interrupted_generation_jobs(database_session)

    assert job.status == GenerationJobStatus.FAILED
    assert job.error_code == "generation_interrupted"
    assert job.attempt_diagnostics[0]["status"] == "interrupted"


def test_empty_queue(database_session):
    provider = Mock()

    result = process(database_session, provider)

    assert result == GenerationProcessingResult.NO_JOBS
    provider.generate.assert_not_called()


def test_corrupted_snapshot(database_session, snapshot):
    job = schedule(database_session, snapshot)

    job.input_snapshot = {"invalid": True}
    database_session.flush()

    provider = Mock()

    result = process(database_session, provider)

    assert result == GenerationProcessingResult.FAILED
    assert job.error_code == "invalid_generation_snapshot"
    provider.generate.assert_not_called()
