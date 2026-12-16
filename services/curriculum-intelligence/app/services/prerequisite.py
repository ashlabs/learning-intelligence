"""Retrieve and manage curriculum prerequisite graphs."""

from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.generation.prerequisite import PrerequisiteGenerationResult
from app.generation.prerequisite_validation import (
    find_redundant_prerequisites,
    validate_prerequisite_batch,
    validate_prerequisite_graph,
)
from app.generation.validation import CurriculumValidationError
from app.models.curriculum import Curriculum
from app.models.curriculum_source import (
    CurriculumSource,
    ExtractionStatus,
)
from app.models.prerequisite import (
    Prerequisite,
    PrerequisiteProvenanceType,
)
from app.schemas.curriculum_structure import SourceReference
from app.schemas.prerequisite import (
    PrerequisiteContent,
    PrerequisiteGraphResponse,
    PrerequisiteGraphUpdate,
    PrerequisitePair,
    PrerequisiteResponse,
)
from app.schemas.prerequisite_generation import PrerequisiteGenerationOutput
from app.services.curriculum import (
    get_curriculum,
    validate_draft,
    validate_revision,
)
from app.services.curriculum_structure import load_structure_entities
from app.services.prerequisite_snapshot import PrerequisiteGenerationSnapshot
from app.services.processing_job import ProcessingConflictError


def load_prerequisite_entities(
    session: Session,
    objective_ids: set[UUID],
) -> dict[tuple[UUID, UUID], Prerequisite]:
    """Load prerequisite relationships indexed by objective pair."""

    if not objective_ids:
        return {}

    prerequisites = session.scalars(
        select(Prerequisite)
        .where(
            or_(
                Prerequisite.objective_id.in_(objective_ids),
                Prerequisite.prerequisite_objective_id.in_(objective_ids),
            )
        )
        .order_by(
            Prerequisite.objective_id,
            Prerequisite.prerequisite_objective_id,
        )
    ).all()

    relationships = [
        (
            str(item.objective_id),
            str(item.prerequisite_objective_id),
        )
        for item in prerequisites
    ]

    validate_prerequisite_graph(
        {str(identifier) for identifier in objective_ids},
        relationships,
    )

    return {(item.objective_id, item.prerequisite_objective_id): item for item in prerequisites}


def get_prerequisite_graph(
    session: Session,
    account_id: UUID,
    curriculum_id: UUID,
) -> PrerequisiteGraphResponse:
    """Retrieve the curriculum prerequisite graph."""

    curriculum = get_curriculum(
        session,
        account_id,
        curriculum_id,
        lock=True,
    )

    _, _, objectives = load_structure_entities(session, curriculum_id)

    prerequisites = load_prerequisite_entities(session, set(objectives))

    redundant = find_redundant_prerequisites(
        [
            (str(objective_id), str(prerequisite_id))
            for objective_id, prerequisite_id in prerequisites
        ]
    )

    return PrerequisiteGraphResponse(
        curriculum_id=curriculum.curriculum_id,
        draft_revision=curriculum.draft_revision,
        prerequisites=[
            PrerequisiteResponse(
                prerequisite_id=item.prerequisite_id,
                objective_id=item.objective_id,
                prerequisite_objective_id=item.prerequisite_objective_id,
                dependency_type=item.dependency_type,
                provenance_type=item.provenance_type,
                rationale=item.rationale,
                source_references=item.source_references,
            )
            for item in prerequisites.values()
        ],
        redundant_relationships=[
            PrerequisitePair(
                objective_id=UUID(objective_id),
                prerequisite_objective_id=UUID(prerequisite_id),
            )
            for objective_id, prerequisite_id in redundant
        ],
    )


class ResolvedPrerequisite(PrerequisiteContent):
    """Validated relationship ready for persistence."""

    provenance_type: PrerequisiteProvenanceType


def resolve_generated_prerequisites(
    snapshot: PrerequisiteGenerationSnapshot,
    result: PrerequisiteGenerationResult,
) -> list[ResolvedPrerequisite]:
    """Resolve generated relationships to persistent identifiers."""

    validate_prerequisite_batch(
        snapshot.generation_input,
        PrerequisiteGenerationOutput(results=result.results),
    )

    relationships = []

    for objective in result.results:
        for prerequisite in objective.prerequisites:
            references = [
                SourceReference.model_validate(
                    {
                        **snapshot.evidence_references[evidence_id],
                        "derivation": prerequisite.provenance_type,
                    }
                )
                for evidence_id in prerequisite.source_evidence_ids
            ]

            relationships.append(
                ResolvedPrerequisite(
                    objective_id=snapshot.objective_identifiers[objective.objective_id],
                    prerequisite_objective_id=snapshot.objective_identifiers[
                        prerequisite.prerequisite_objective_id
                    ],
                    dependency_type=prerequisite.dependency_type,
                    provenance_type=prerequisite.provenance_type,
                    rationale=prerequisite.rationale,
                    source_references=references,
                )
            )

    validate_prerequisite_graph(
        {str(identifier) for identifier in snapshot.objective_identifiers.values()},
        [
            (
                str(item.objective_id),
                str(item.prerequisite_objective_id),
            )
            for item in relationships
        ],
    )

    return relationships


def validate_prerequisite_references(
    session: Session,
    curriculum_id: UUID,
    relationships: list[ResolvedPrerequisite],
) -> None:
    """Validate source ownership and evidence reference integrity."""

    if not any(item.source_references for item in relationships):
        return

    sources = session.scalars(
        select(CurriculumSource).where(
            CurriculumSource.curriculum_id == curriculum_id,
            CurriculumSource.extraction_status == ExtractionStatus.EXTRACTED,
        )
    ).all()

    valid_references = {
        (source.source_id, segment["segment_id"]): segment
        for source in sources
        for segment in (source.extraction_segments or [])
    }

    for item in relationships:
        seen = set()

        for reference in item.source_references:
            key = (reference.source_id, reference.segment_id)

            if key not in valid_references:
                raise CurriculumValidationError("Invalid prerequisite source reference")

            if key in seen:
                raise CurriculumValidationError("Duplicate prerequisite source reference")

            seen.add(key)
            segment = valid_references[key]

            for field in (
                "reference_type",
                "page_number",
                "start_line",
                "end_line",
                "heading_path",
            ):
                supplied = getattr(reference, field)

                if supplied is not None and supplied != segment.get(field):
                    raise CurriculumValidationError(
                        f"Inconsistent prerequisite source reference: {field}"
                    )


def replace_prerequisites(
    session: Session,
    curriculum: Curriculum,
    relationships: list[ResolvedPrerequisite],
    overwrite_existing: bool,
) -> dict:
    """Persist a complete prerequisite graph within a transaction.

    The caller must lock the curriculum, validate its revision
    and status, and manage transaction commit or rollback.
    """

    _, _, objectives = load_structure_entities(session, curriculum.curriculum_id)

    objective_ids = set(objectives)

    validate_prerequisite_graph(
        {str(identifier) for identifier in objective_ids},
        [
            (
                str(item.objective_id),
                str(item.prerequisite_objective_id),
            )
            for item in relationships
        ],
    )

    for item in relationships:
        if (
            item.provenance_type == PrerequisiteProvenanceType.EXPLICIT
            and not item.source_references
        ):
            raise CurriculumValidationError("Explicit prerequisite lacks source evidence")

    validate_prerequisite_references(
        session,
        curriculum.curriculum_id,
        relationships,
    )

    existing = load_prerequisite_entities(session, objective_ids)

    if existing and not overwrite_existing:
        raise ProcessingConflictError("Existing prerequisites require overwrite confirmation")

    retained_pairs = set()

    for item in relationships:
        pair = (
            item.objective_id,
            item.prerequisite_objective_id,
        )

        retained_pairs.add(pair)

        entity = existing.get(pair)

        if entity is None:
            entity = Prerequisite(
                objective_id=item.objective_id,
                prerequisite_objective_id=item.prerequisite_objective_id,
            )
            session.add(entity)

        entity.dependency_type = item.dependency_type
        entity.provenance_type = item.provenance_type
        entity.rationale = item.rationale
        entity.source_references = [
            reference.model_dump(mode="json", exclude_none=True)
            for reference in item.source_references
        ]

    for pair, entity in existing.items():
        if pair not in retained_pairs:
            session.delete(entity)

    session.flush()

    return {
        "relationship_count": len(relationships),
        "inserted_count": len(retained_pairs - existing.keys()),
        "retained_count": len(retained_pairs & existing.keys()),
        "removed_count": len(existing.keys() - retained_pairs),
    }


def resolve_reviewed_prerequisite(
    content: PrerequisiteContent,
    existing: Prerequisite | None,
) -> ResolvedPrerequisite:
    """Preserve provenance unless relationship content changes."""

    provenance = PrerequisiteProvenanceType.MANUAL

    if existing is not None:
        existing_references = sorted(
            SourceReference.model_validate(reference).model_dump_json(exclude_none=True)
            for reference in existing.source_references
        )

        submitted_references = sorted(
            reference.model_dump_json(exclude_none=True) for reference in content.source_references
        )

        if (
            existing.dependency_type == content.dependency_type
            and existing.rationale == content.rationale
            and existing_references == submitted_references
        ):
            provenance = existing.provenance_type

    return ResolvedPrerequisite(
        **content.model_dump(),
        provenance_type=provenance,
    )


def update_prerequisite_graph(
    session: Session,
    account_id: UUID,
    curriculum_id: UUID,
    request: PrerequisiteGraphUpdate,
) -> PrerequisiteGraphResponse:
    """Save a reviewed prerequisite graph atomically."""

    try:
        curriculum = get_curriculum(
            session,
            account_id,
            curriculum_id,
            lock=True,
        )

        validate_draft(curriculum)
        validate_revision(curriculum, request.expected_revision)

        if curriculum.approved_at is not None:
            raise ProcessingConflictError("Previously approved curriculum cannot be modified")

        _, _, objectives = load_structure_entities(session, curriculum_id)

        existing = load_prerequisite_entities(session, set(objectives))

        relationships = [
            resolve_reviewed_prerequisite(
                content,
                existing.get(
                    (
                        content.objective_id,
                        content.prerequisite_objective_id,
                    )
                ),
            )
            for content in request.prerequisites
        ]

        replace_prerequisites(
            session,
            curriculum,
            relationships,
            overwrite_existing=True,
        )

        curriculum.draft_revision += 1
        session.flush()

        response = get_prerequisite_graph(
            session,
            account_id,
            curriculum_id,
        )

        session.commit()

        return response

    except Exception:
        session.rollback()
        raise
