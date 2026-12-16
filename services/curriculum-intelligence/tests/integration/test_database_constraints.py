"""Verify curriculum persistence and PostgreSQL constraints."""

from datetime import UTC, date, datetime
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.models import (
    CanonicalSkill,
    Curriculum,
    CurriculumAssociation,
    CurriculumProcessingJob,
    CurriculumSource,
    LearningObjective,
    Prerequisite,
    SkillMapping,
    Topic,
    Unit,
)
from app.models.prerequisite import PrerequisiteProvenanceType


def persist(session, entity):
    """Insert an entity and execute database constraints."""
    session.add(entity)
    session.flush()
    return entity


@pytest.fixture
def curriculum(database_session):
    account_id = uuid4()

    return persist(
        database_session,
        Curriculum(
            title="Integration Test Mathematics",
            subject="Mathematics",
            language="en",
            created_by_account_id=account_id,
            status="approved",
            approved_at=datetime.now(UTC),
            approved_by_account_id=account_id,
        ),
    )


@pytest.fixture
def skill(database_session):
    return persist(
        database_session,
        CanonicalSkill(
            skill_code=f"TEST-{uuid4()}",
            name="Fraction Addition",
            description="Add fractions",
            subject="Mathematics",
        ),
    )


@pytest.fixture
def objective(database_session, curriculum):
    unit = persist(
        database_session,
        Unit(
            curriculum_id=curriculum.curriculum_id,
            title="Number Systems",
            sequence_order=1,
        ),
    )

    topic = persist(
        database_session,
        Topic(
            unit_id=unit.unit_id,
            title="Fractions",
            sequence_order=1,
        ),
    )

    return persist(
        database_session,
        LearningObjective(
            topic_id=topic.topic_id,
            title="Add fractions",
            description="Calculate sums of fractions",
            sequence_order=1,
            success_criteria=["Calculate the correct sum"],
        ),
    )


def assert_constraint(session, entity, constraint_name):
    """Verify rejection by the intended database constraint."""
    with pytest.raises(IntegrityError) as error, session.begin_nested():
        session.add(entity)
        session.flush()
        session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))

    assert error.value.orig.diag.constraint_name == constraint_name


def test_valid_curriculum_hierarchy(database_session, objective):
    database_session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))

    assert objective.objective_id is not None

    retrieved = database_session.get(
        LearningObjective,
        objective.objective_id,
    )

    assert retrieved.title == "Add fractions"


def test_invalid_foreign_key(database_session):
    assert_constraint(
        database_session,
        Unit(
            curriculum_id=uuid4(),
            title="Invalid unit",
            sequence_order=1,
        ),
        "fk_units_curriculum_id_curricula",
    )


def test_duplicate_skill_code(database_session, skill):
    assert_constraint(
        database_session,
        CanonicalSkill(
            skill_code=skill.skill_code,
            name="Duplicate skill",
            description="Duplicate definition",
            subject="Mathematics",
        ),
        "uq_canonical_skills_skill_code",
    )


def test_duplicate_source_hash(database_session, curriculum):
    def create_source():
        return CurriculumSource(
            curriculum_id=curriculum.curriculum_id,
            original_filename="syllabus.txt",
            media_type="text/plain",
            file_size_bytes=100,
            content_hash="a" * 64,
            storage_key=str(uuid4()),
            uploaded_by_account_id=uuid4(),
        )

    persist(database_session, create_source())

    assert_constraint(
        database_session,
        create_source(),
        "uq_curriculum_sources_curriculum_hash",
    )


def test_self_referencing_prerequisite(database_session, objective):
    assert_constraint(
        database_session,
        Prerequisite(
            objective_id=objective.objective_id,
            prerequisite_objective_id=objective.objective_id,
            dependency_type="required",
            rationale="Invalid self dependency",
            provenance_type=PrerequisiteProvenanceType.INFERRED,
        ),
        "ck_prerequisites_no_self_dependency",
    )


def test_duplicate_skill_mapping(database_session, objective, skill):
    def create_mapping():
        return SkillMapping(
            objective_id=objective.objective_id,
            skill_id=skill.skill_id,
            alignment_type="direct",
            rationale="Direct skill alignment",
            mapping_method="manual",
        )

    persist(database_session, create_mapping())

    assert_constraint(
        database_session,
        create_mapping(),
        "uq_skill_mappings_objective_skill",
    )


def test_invalid_participation_dates(database_session, curriculum):
    assert_constraint(
        database_session,
        CurriculumAssociation(
            curriculum_id=curriculum.curriculum_id,
            learning_context_id=uuid4(),
            associated_by_account_id=uuid4(),
            start_date=date(2026, 12, 31),
            end_date=date(2026, 12, 1),
        ),
        "ck_curriculum_associations_valid_participation_dates",
    )


def test_duplicate_active_association(database_session, curriculum):
    context_id = uuid4()

    def create_association():
        return CurriculumAssociation(
            curriculum_id=curriculum.curriculum_id,
            learning_context_id=context_id,
            associated_by_account_id=uuid4(),
            status="active",
        )

    persist(database_session, create_association())

    assert_constraint(
        database_session,
        create_association(),
        "uq_curriculum_associations_active_pair",
    )


def test_concurrent_generation_jobs(database_session, curriculum):
    persist(
        database_session,
        CurriculumProcessingJob(
            curriculum_id=curriculum.curriculum_id,
            operation_type="structure_generation",
            input_revision=0,
        ),
    )

    assert_constraint(
        database_session,
        CurriculumProcessingJob(
            curriculum_id=curriculum.curriculum_id,
            operation_type="skill_mapping_generation",
            input_revision=0,
        ),
        "uq_processing_jobs_active_generation",
    )


def test_runtime_schema_permissions(database_session):
    result = (
        database_session.execute(
            text("""
            SELECT
                current_user AS role,
                has_schema_privilege(
                    current_user,
                    'curriculum_intelligence',
                    'USAGE'
                ) AS schema_usage,
                has_schema_privilege(
                    current_user,
                    'curriculum_intelligence',
                    'CREATE'
                ) AS schema_create
        """)
        )
        .mappings()
        .one()
    )

    assert result["role"] == "curriculum_intelligence_app"
    assert result["schema_usage"] is True
    assert result["schema_create"] is False
