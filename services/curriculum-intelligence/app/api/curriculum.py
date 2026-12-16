"""Curriculum management API endpoints."""

from contextlib import contextmanager
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy.orm import Session

from app.api.dependencies import get_active_account
from app.database.dependencies import get_database_session
from app.generation.validation import CurriculumValidationError
from app.integrations.identity_profile import ActiveAccount
from app.models.curriculum import CurriculumStatus
from app.schemas.curriculum import (
    CurriculumCreate,
    CurriculumListResponse,
    CurriculumResponse,
    CurriculumRevisionRequest,
    CurriculumUpdate,
)
from app.schemas.curriculum_publication import (
    CurriculumApprovalRequest,
    CurriculumReadinessResponse,
    PublishedCurriculumResponse,
)
from app.schemas.curriculum_structure import (
    CurriculumStructureResponse,
    CurriculumStructureUpdate,
    StructureGenerationRequest,
)
from app.schemas.prerequisite import (
    PrerequisiteGenerationRequest,
    PrerequisiteGraphResponse,
    PrerequisiteGraphUpdate,
)
from app.schemas.processing_job import ProcessingJobResponse
from app.schemas.skill_mapping import (
    CurriculumSkillMappingResponse,
    ObjectiveSkillMappingReview,
    SkillMappingGenerationRequest,
)
from app.services.curriculum import (
    CurriculumNotFoundError,
    CurriculumRevisionError,
    CurriculumStateError,
    create_curriculum,
    delete_curriculum,
    get_curriculum,
    list_curricula,
    update_curriculum,
)
from app.services.curriculum_publication import (
    CurriculumReadinessError,
    approve_curriculum,
    archive_curriculum,
    get_curriculum_readiness,
    get_published_curriculum,
    return_curriculum_to_draft,
    submit_curriculum_for_review,
)
from app.services.curriculum_structure import (
    StructureValidationError,
    get_curriculum_structure,
    update_curriculum_structure,
)
from app.services.prerequisite import (
    get_prerequisite_graph,
    update_prerequisite_graph,
)
from app.services.processing_job import (
    ProcessingConflictError,
    get_latest_prerequisite_generation,
    get_latest_skill_mapping_generation,
    get_latest_structure_generation,
    schedule_prerequisite_generation,
    schedule_skill_mapping_generation,
    schedule_structure_generation,
)
from app.services.skill_mapping import (
    SkillMappingObjectiveNotFoundError,
    get_curriculum_skill_mappings,
    review_objective_skill_mappings,
)

router = APIRouter(
    prefix="/api/v1/curricula",
    tags=["Curricula"],
)

DatabaseSession = Annotated[
    Session,
    Depends(get_database_session),
]

AuthorizedAccount = Annotated[
    ActiveAccount,
    Depends(get_active_account),
]


@router.post("", response_model=CurriculumResponse, status_code=201)
def create(
    request: CurriculumCreate,
    session: DatabaseSession,
    account: AuthorizedAccount,
):
    """Create a draft curriculum."""
    return create_curriculum(
        session,
        account.account_id,
        request,
    )


@router.get("", response_model=CurriculumListResponse)
def list_owned_curricula(
    session: DatabaseSession,
    account: AuthorizedAccount,
    curriculum_status: Annotated[
        CurriculumStatus | None,
        Query(alias="status"),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """List accessible curricula."""
    curricula, total = list_curricula(
        session,
        account.account_id,
        curriculum_status,
        limit=limit,
        offset=offset,
    )

    return CurriculumListResponse(
        items=[CurriculumResponse.model_validate(curriculum) for curriculum in curricula],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{curriculum_id}", response_model=CurriculumResponse)
def retrieve(
    curriculum_id: UUID,
    session: DatabaseSession,
    account: AuthorizedAccount,
):
    """Retrieve an accessible curriculum."""
    try:
        return get_curriculum(
            session,
            account.account_id,
            curriculum_id,
        )

    except CurriculumNotFoundError as error:
        raise HTTPException(
            status_code=404,
            detail=str(error),
        ) from None


@router.patch("/{curriculum_id}", response_model=CurriculumResponse)
def update(
    curriculum_id: UUID,
    request: CurriculumUpdate,
    session: DatabaseSession,
    account: AuthorizedAccount,
):
    """Update draft curriculum metadata."""
    try:
        return update_curriculum(
            session,
            account.account_id,
            curriculum_id,
            request,
        )

    except CurriculumNotFoundError as error:
        raise HTTPException(
            status_code=404,
            detail=str(error),
        ) from None

    except (CurriculumStateError, CurriculumRevisionError) as error:
        raise HTTPException(
            status_code=409,
            detail=str(error),
        ) from None


@router.delete("/{curriculum_id}", status_code=204)
def delete(
    curriculum_id: UUID,
    session: DatabaseSession,
    account: AuthorizedAccount,
    expected_revision: Annotated[int, Query(ge=0)],
):
    """Delete an eligible draft curriculum."""
    try:
        delete_curriculum(
            session,
            account.account_id,
            curriculum_id,
            expected_revision,
        )

        return Response(status_code=204)

    except CurriculumNotFoundError as error:
        raise HTTPException(
            status_code=404,
            detail=str(error),
        ) from None

    except (CurriculumStateError, CurriculumRevisionError) as error:
        raise HTTPException(
            status_code=409,
            detail=str(error),
        ) from None


@router.post(
    "/{curriculum_id}/generate-structure",
    response_model=ProcessingJobResponse,
    status_code=202,
)
def generate_structure(
    curriculum_id: UUID,
    request: StructureGenerationRequest,
    session: DatabaseSession,
    account: AuthorizedAccount,
):
    """Schedule asynchronous curriculum structure generation."""
    try:
        return schedule_structure_generation(
            session,
            account.account_id,
            curriculum_id,
            request.expected_revision,
            request.overwrite_existing,
        )
    except CurriculumNotFoundError as error:
        raise HTTPException(404, detail=str(error)) from None
    except (
        CurriculumStateError,
        CurriculumRevisionError,
        ProcessingConflictError,
    ) as error:
        raise HTTPException(409, detail=str(error)) from None


@router.get(
    "/{curriculum_id}/generation-status",
    response_model=ProcessingJobResponse | None,
)
def retrieve_generation_status(
    curriculum_id: UUID,
    session: DatabaseSession,
    account: AuthorizedAccount,
):
    """Retrieve the latest structure generation job."""
    try:
        return get_latest_structure_generation(
            session,
            account.account_id,
            curriculum_id,
        )
    except CurriculumNotFoundError as error:
        raise HTTPException(404, detail=str(error)) from None


@router.get(
    "/{curriculum_id}/structure",
    response_model=CurriculumStructureResponse,
)
def retrieve_structure(
    curriculum_id: UUID,
    session: DatabaseSession,
    account: AuthorizedAccount,
):
    """Retrieve the current curriculum hierarchy."""
    try:
        return get_curriculum_structure(
            session,
            account.account_id,
            curriculum_id,
        )
    except CurriculumNotFoundError as error:
        raise HTTPException(404, detail=str(error)) from None


@router.put(
    "/{curriculum_id}/structure",
    response_model=CurriculumStructureResponse,
)
def save_structure(
    curriculum_id: UUID,
    request: CurriculumStructureUpdate,
    session: DatabaseSession,
    account: AuthorizedAccount,
):
    """Save a reviewed curriculum hierarchy."""
    try:
        return update_curriculum_structure(
            session,
            account.account_id,
            curriculum_id,
            request,
        )
    except CurriculumNotFoundError as error:
        raise HTTPException(404, detail=str(error)) from None
    except (
        CurriculumStateError,
        CurriculumRevisionError,
        ProcessingConflictError,
    ) as error:
        raise HTTPException(409, detail=str(error)) from None
    except StructureValidationError as error:
        raise HTTPException(422, detail=str(error)) from None


@router.post(
    "/{curriculum_id}/generate-prerequisites",
    response_model=ProcessingJobResponse,
    status_code=202,
)
def generate_prerequisites(
    curriculum_id: UUID,
    request: PrerequisiteGenerationRequest,
    session: DatabaseSession,
    account: AuthorizedAccount,
):
    """Schedule asynchronous prerequisite generation."""

    try:
        return schedule_prerequisite_generation(
            session,
            account.account_id,
            curriculum_id,
            request.expected_revision,
            request.overwrite_existing,
        )
    except CurriculumNotFoundError as error:
        raise HTTPException(404, detail=str(error)) from None
    except (
        CurriculumStateError,
        CurriculumRevisionError,
        ProcessingConflictError,
    ) as error:
        raise HTTPException(409, detail=str(error)) from None


@router.get(
    "/{curriculum_id}/prerequisite-generation-status",
    response_model=ProcessingJobResponse | None,
)
def retrieve_prerequisite_generation_status(
    curriculum_id: UUID,
    session: DatabaseSession,
    account: AuthorizedAccount,
):
    """Retrieve the latest prerequisite generation job."""

    try:
        return get_latest_prerequisite_generation(
            session,
            account.account_id,
            curriculum_id,
        )
    except CurriculumNotFoundError as error:
        raise HTTPException(404, detail=str(error)) from None


@router.get(
    "/{curriculum_id}/prerequisites",
    response_model=PrerequisiteGraphResponse,
)
def retrieve_prerequisites(
    curriculum_id: UUID,
    session: DatabaseSession,
    account: AuthorizedAccount,
):
    """Retrieve the current prerequisite graph."""

    try:
        return get_prerequisite_graph(
            session,
            account.account_id,
            curriculum_id,
        )
    except CurriculumNotFoundError as error:
        raise HTTPException(404, detail=str(error)) from None
    except CurriculumValidationError:
        raise HTTPException(
            409,
            detail="Persisted prerequisite graph is invalid",
        ) from None


@router.put(
    "/{curriculum_id}/prerequisites",
    response_model=PrerequisiteGraphResponse,
)
def save_prerequisites(
    curriculum_id: UUID,
    request: PrerequisiteGraphUpdate,
    session: DatabaseSession,
    account: AuthorizedAccount,
):
    """Save a reviewed prerequisite graph."""

    try:
        return update_prerequisite_graph(
            session,
            account.account_id,
            curriculum_id,
            request,
        )
    except CurriculumNotFoundError as error:
        raise HTTPException(404, detail=str(error)) from None
    except (
        CurriculumStateError,
        CurriculumRevisionError,
        ProcessingConflictError,
    ) as error:
        raise HTTPException(409, detail=str(error)) from None
    except CurriculumValidationError as error:
        raise HTTPException(422, detail=str(error)) from None


@router.post(
    "/{curriculum_id}/generate-skill-mappings",
    response_model=ProcessingJobResponse,
    status_code=202,
)
def generate_skill_mappings(
    curriculum_id: UUID,
    request: SkillMappingGenerationRequest,
    session: DatabaseSession,
    account: AuthorizedAccount,
):
    """Schedule asynchronous skill mapping generation."""

    try:
        return schedule_skill_mapping_generation(
            session,
            account.account_id,
            curriculum_id,
            request.expected_revision,
            request.overwrite_existing,
        )
    except CurriculumNotFoundError as error:
        raise HTTPException(404, detail=str(error)) from None
    except (
        CurriculumStateError,
        CurriculumRevisionError,
        ProcessingConflictError,
    ) as error:
        raise HTTPException(409, detail=str(error)) from None


@router.get(
    "/{curriculum_id}/skill-mapping-generation-status",
    response_model=ProcessingJobResponse | None,
)
def retrieve_skill_mapping_generation_status(
    curriculum_id: UUID,
    session: DatabaseSession,
    account: AuthorizedAccount,
):
    """Retrieve the latest skill mapping generation job."""

    try:
        return get_latest_skill_mapping_generation(session, account.account_id, curriculum_id)
    except CurriculumNotFoundError as error:
        raise HTTPException(404, detail=str(error)) from None


@router.get(
    "/{curriculum_id}/skill-mappings",
    response_model=CurriculumSkillMappingResponse,
)
def retrieve_skill_mappings(
    curriculum_id: UUID,
    session: DatabaseSession,
    account: AuthorizedAccount,
):
    """Retrieve objective mapping and resolution status."""

    try:
        return get_curriculum_skill_mappings(session, account.account_id, curriculum_id)
    except CurriculumNotFoundError as error:
        raise HTTPException(404, detail=str(error)) from None


@router.put(
    "/{curriculum_id}/objectives/{objective_id}/skill-mappings",
    response_model=CurriculumSkillMappingResponse,
)
def review_skill_mappings(
    curriculum_id: UUID,
    objective_id: UUID,
    request: ObjectiveSkillMappingReview,
    session: DatabaseSession,
    account: AuthorizedAccount,
):
    """Review one objective's canonical skill mappings."""

    try:
        return review_objective_skill_mappings(
            session,
            account.account_id,
            curriculum_id,
            objective_id,
            request,
        )
    except (
        CurriculumNotFoundError,
        SkillMappingObjectiveNotFoundError,
    ) as error:
        raise HTTPException(404, detail=str(error)) from None
    except (
        CurriculumStateError,
        CurriculumRevisionError,
        ProcessingConflictError,
    ) as error:
        raise HTTPException(409, detail=str(error)) from None
    except CurriculumValidationError as error:
        raise HTTPException(422, detail=str(error)) from None


@contextmanager
def _publication_errors():
    """Translate publication service errors into HTTP responses."""
    try:
        yield

    except CurriculumNotFoundError as error:
        raise HTTPException(404, detail=str(error)) from None

    except CurriculumReadinessError as error:
        raise HTTPException(
            409,
            detail={
                "message": str(error),
                "issues": [issue.model_dump(mode="json") for issue in error.issues],
            },
        ) from None

    except (CurriculumStateError, CurriculumRevisionError) as error:
        raise HTTPException(409, detail=str(error)) from None

    except CurriculumValidationError as error:
        raise HTTPException(422, detail=str(error)) from None


@router.get(
    "/{curriculum_id}/readiness",
    response_model=CurriculumReadinessResponse,
)
def retrieve_readiness(
    curriculum_id: UUID,
    session: DatabaseSession,
    account: AuthorizedAccount,
):
    """Retrieve curriculum approval readiness."""
    with _publication_errors():
        return get_curriculum_readiness(session, account.account_id, curriculum_id)


@router.post(
    "/{curriculum_id}/submit-for-review",
    response_model=CurriculumResponse,
)
def submit_for_review(
    curriculum_id: UUID,
    request: CurriculumRevisionRequest,
    session: DatabaseSession,
    account: AuthorizedAccount,
):
    """Submit a ready curriculum for final review."""
    with _publication_errors():
        return submit_curriculum_for_review(session, account.account_id, curriculum_id, request)


@router.post(
    "/{curriculum_id}/return-to-draft",
    response_model=CurriculumResponse,
)
def return_to_draft(
    curriculum_id: UUID,
    request: CurriculumRevisionRequest,
    session: DatabaseSession,
    account: AuthorizedAccount,
):
    """Return an unapproved curriculum to its editable state."""
    with _publication_errors():
        return return_curriculum_to_draft(session, account.account_id, curriculum_id, request)


@router.post(
    "/{curriculum_id}/approve",
    response_model=CurriculumResponse,
)
def approve(
    curriculum_id: UUID,
    request: CurriculumApprovalRequest,
    session: DatabaseSession,
    account: AuthorizedAccount,
):
    """Approve and publish a reviewed curriculum."""
    with _publication_errors():
        return approve_curriculum(session, account.account_id, curriculum_id, request)


@router.post(
    "/{curriculum_id}/archive",
    response_model=CurriculumResponse,
)
def archive(
    curriculum_id: UUID,
    request: CurriculumRevisionRequest,
    session: DatabaseSession,
    account: AuthorizedAccount,
):
    """Archive a previously approved curriculum."""
    with _publication_errors():
        return archive_curriculum(session, account.account_id, curriculum_id, request)


@router.get(
    "/{curriculum_id}/published",
    response_model=PublishedCurriculumResponse,
)
def retrieve_published(
    curriculum_id: UUID,
    session: DatabaseSession,
    account: AuthorizedAccount,
):
    """Retrieve a published curriculum."""
    with _publication_errors():
        return get_published_curriculum(session, account.account_id, curriculum_id)
