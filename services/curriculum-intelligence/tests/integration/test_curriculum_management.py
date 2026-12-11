"""Integration tests for curriculum management."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from app.models.curriculum import CurriculumStatus
from app.models.unit import Unit
from app.schemas.curriculum import (
    CurriculumCreate,
    CurriculumUpdate,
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


@pytest.fixture
def account_id():
    return uuid4()


@pytest.fixture
def curriculum(database_session, account_id):
    return create_curriculum(
        database_session,
        account_id,
        CurriculumCreate(
            title="Grade 7 Mathematics",
            subject="Mathematics",
            grade_level="7",
        ),
    )


def test_create_curriculum(curriculum, account_id):
    assert curriculum.curriculum_id is not None
    assert curriculum.created_by_account_id == account_id
    assert curriculum.status == CurriculumStatus.DRAFT
    assert curriculum.draft_revision == 0
    assert curriculum.language == "en"
    assert curriculum.approved_at is None


def test_retrieve_owned_curriculum(database_session, account_id, curriculum):
    result = get_curriculum(
        database_session,
        account_id,
        curriculum.curriculum_id,
    )

    assert result.curriculum_id == curriculum.curriculum_id


def test_retrieve_unknown_curriculum(database_session, account_id):
    with pytest.raises(CurriculumNotFoundError):
        get_curriculum(
            database_session,
            account_id,
            uuid4(),
        )


def test_reject_unauthorized_retrieval(database_session, curriculum):
    with pytest.raises(CurriculumNotFoundError):
        get_curriculum(
            database_session,
            uuid4(),
            curriculum.curriculum_id,
        )


def test_list_owned_curricula(database_session, account_id, curriculum):
    create_curriculum(
        database_session,
        uuid4(),
        CurriculumCreate(
            title="Another curriculum",
            subject="Mathematics",
        ),
    )

    results, total = list_curricula(
        database_session,
        account_id,
    )

    assert total == 1
    assert len(results) == 1
    assert results[0].curriculum_id == curriculum.curriculum_id


def test_filter_curricula_by_status(database_session, account_id, curriculum):
    results, total = list_curricula(
        database_session,
        account_id,
        CurriculumStatus.APPROVED,
    )

    assert results == []
    assert total == 0

    results, total = list_curricula(
        database_session,
        account_id,
        CurriculumStatus.DRAFT,
    )

    assert total == 1


def test_curriculum_pagination(database_session, account_id, curriculum):
    for index in range(4):
        create_curriculum(
            database_session,
            account_id,
            CurriculumCreate(
                title=f"Curriculum {index}",
                subject="Mathematics",
            ),
        )

    first, total = list_curricula(
        database_session,
        account_id,
        limit=2,
        offset=0,
    )

    second, _ = list_curricula(
        database_session,
        account_id,
        limit=2,
        offset=2,
    )

    assert total == 5
    assert len(first) == 2
    assert len(second) == 2

    assert not ({item.curriculum_id for item in first} & {item.curriculum_id for item in second})


def test_update_curriculum(database_session, account_id, curriculum):
    result = update_curriculum(
        database_session,
        account_id,
        curriculum.curriculum_id,
        CurriculumUpdate(
            expected_revision=0,
            title="Updated Mathematics Curriculum",
        ),
    )

    assert result.title == "Updated Mathematics Curriculum"
    assert result.draft_revision == 1


def test_unchanged_update_preserves_revision(database_session, account_id, curriculum):
    result = update_curriculum(
        database_session,
        account_id,
        curriculum.curriculum_id,
        CurriculumUpdate(
            expected_revision=0,
            title=curriculum.title,
        ),
    )

    assert result.draft_revision == 0


def test_clear_optional_attribute(database_session, account_id, curriculum):
    result = update_curriculum(
        database_session,
        account_id,
        curriculum.curriculum_id,
        CurriculumUpdate(
            expected_revision=0,
            grade_level=None,
        ),
    )

    assert result.grade_level is None
    assert result.draft_revision == 1


def test_reject_stale_update(database_session, account_id, curriculum):
    update_curriculum(
        database_session,
        account_id,
        curriculum.curriculum_id,
        CurriculumUpdate(
            expected_revision=0,
            title="First update",
        ),
    )

    with pytest.raises(CurriculumRevisionError):
        update_curriculum(
            database_session,
            account_id,
            curriculum.curriculum_id,
            CurriculumUpdate(
                expected_revision=0,
                title="Stale update",
            ),
        )

    result = get_curriculum(
        database_session,
        account_id,
        curriculum.curriculum_id,
    )

    assert result.title == "First update"
    assert result.draft_revision == 1


def test_reject_unauthorized_update(database_session, curriculum):
    with pytest.raises(CurriculumNotFoundError):
        update_curriculum(
            database_session,
            uuid4(),
            curriculum.curriculum_id,
            CurriculumUpdate(
                expected_revision=0,
                title="Unauthorized update",
            ),
        )


def test_reject_approved_curriculum_update(database_session, account_id, curriculum):
    curriculum.status = CurriculumStatus.APPROVED
    curriculum.approved_at = datetime.now(UTC)
    curriculum.approved_by_account_id = account_id

    database_session.commit()

    with pytest.raises(CurriculumStateError):
        update_curriculum(
            database_session,
            account_id,
            curriculum.curriculum_id,
            CurriculumUpdate(
                expected_revision=0,
                title="Invalid modification",
            ),
        )


def test_delete_empty_draft(database_session, account_id, curriculum):
    curriculum_id = curriculum.curriculum_id

    delete_curriculum(
        database_session,
        account_id,
        curriculum_id,
        expected_revision=0,
    )

    with pytest.raises(CurriculumNotFoundError):
        get_curriculum(
            database_session,
            account_id,
            curriculum_id,
        )


def test_reject_unauthorized_deletion(database_session, curriculum):
    with pytest.raises(CurriculumNotFoundError):
        delete_curriculum(
            database_session,
            uuid4(),
            curriculum.curriculum_id,
            expected_revision=0,
        )


def test_reject_stale_deletion(database_session, account_id, curriculum):
    with pytest.raises(CurriculumRevisionError):
        delete_curriculum(
            database_session,
            account_id,
            curriculum.curriculum_id,
            expected_revision=1,
        )


def test_reject_deletion_with_dependencies(database_session, account_id, curriculum):
    database_session.add(
        Unit(
            curriculum_id=curriculum.curriculum_id,
            title="Number Systems",
            sequence_order=1,
        )
    )

    database_session.commit()

    with pytest.raises(CurriculumStateError):
        delete_curriculum(
            database_session,
            account_id,
            curriculum.curriculum_id,
            expected_revision=0,
        )


def test_reject_approved_curriculum_deletion(database_session, account_id, curriculum):
    curriculum.status = CurriculumStatus.APPROVED
    curriculum.approved_at = datetime.now(UTC)
    curriculum.approved_by_account_id = account_id

    database_session.commit()

    with pytest.raises(CurriculumStateError):
        delete_curriculum(
            database_session,
            account_id,
            curriculum.curriculum_id,
            expected_revision=0,
        )
