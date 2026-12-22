"""Authorized asynchronous question generation endpoints."""

from contextlib import contextmanager
from uuid import UUID

from fastapi import APIRouter, HTTPException

from app.api.assessment_item import (
    AccessToken,
    AuthorizedAccount,
    DatabaseSession,
)
from app.core.config import (
    AssessmentGenerationSettings,
    CurriculumIntelligenceSettings,
)
from app.integrations.curriculum_grounding import (
    retrieve_grounding_excerpts,
)
from app.integrations.curriculum_intelligence import (
    CurriculumIntegrationError,
    resolve_authoring_context,
)
from app.schemas.question_generation import (
    AssessmentGenerationRequest,
    GenerationJobResponse,
)
from app.services.generation_job import (
    GenerationJobConflictError,
    GenerationJobNotFoundError,
    get_owned_generation_job,
    schedule_generation_job,
)
from app.services.question_generation import (
    GenerationScopeError,
    prepare_generation_snapshot,
)

router = APIRouter(
    prefix="/api/v1",
    tags=["Question Generation"],
)


@contextmanager
def _generation_errors():
    try:
        yield

    except CurriculumIntegrationError as error:
        raise HTTPException(
            error.status_code,
            detail=str(error),
        ) from None

    except GenerationScopeError as error:
        raise HTTPException(422, detail=str(error)) from None

    except GenerationJobNotFoundError as error:
        raise HTTPException(404, detail=str(error)) from None

    except GenerationJobConflictError as error:
        raise HTTPException(409, detail=str(error)) from None


@router.post(
    "/assessment-items/generate",
    response_model=GenerationJobResponse,
    status_code=202,
)
def generate(
    request: AssessmentGenerationRequest,
    session: DatabaseSession,
    account: AuthorizedAccount,
    access_token: AccessToken,
):
    """Authorize, ground and schedule a question generation job."""

    with _generation_errors():
        settings = CurriculumIntelligenceSettings()

        context = resolve_authoring_context(
            access_token,
            settings,
            account_id=account.account_id,
            curriculum_id=request.curriculum_id,
            curriculum_revision=request.curriculum_revision,
            objective_id=request.objective_id,
            skill_id=request.skill_id,
        )

        excerpts = retrieve_grounding_excerpts(
            access_token,
            settings,
            context.scope,
        )

        snapshot = prepare_generation_snapshot(
            request,
            context,
            excerpts,
        )

        job = schedule_generation_job(
            session,
            account.account_id,
            snapshot,
            AssessmentGenerationSettings(),
        )

        session.commit()
        return job


@router.get(
    "/generation-jobs/{job_id}",
    response_model=GenerationJobResponse,
)
def retrieve(
    job_id: UUID,
    session: DatabaseSession,
    account: AuthorizedAccount,
    access_token: AccessToken,
):
    """Retrieve an authorized generation job and result identifier."""

    with _generation_errors():
        job = get_owned_generation_job(
            session,
            account.account_id,
            job_id,
        )

        resolve_authoring_context(
            access_token,
            CurriculumIntelligenceSettings(),
            account_id=account.account_id,
            curriculum_id=job.curriculum_id,
            curriculum_revision=job.curriculum_revision,
            objective_id=job.objective_id,
            skill_id=job.skill_id,
        )

        return job
