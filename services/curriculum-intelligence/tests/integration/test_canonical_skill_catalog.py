"""Verify canonical skill catalog persistence and retrieval."""

from uuid import uuid4

import pytest
from sqlalchemy import select

from app.core.canonical_skills import build_skill_definitions
from app.models.canonical_skill import (
    CanonicalSkill,
    CanonicalSkillStatus,
)
from app.services.canonical_skill import (
    get_canonical_skill,
    list_canonical_skills,
)
from scripts.seed_canonical_skills import seed_canonical_skills


def test_seed_catalog(database_session):
    inserted, unchanged = seed_canonical_skills(database_session)

    assert inserted == 8
    assert unchanged == 0

    skills = list_canonical_skills(database_session)

    assert len(skills) == 8


def test_seed_idempotency(database_session):
    seed_canonical_skills(database_session)

    inserted, unchanged = seed_canonical_skills(database_session)

    assert inserted == 0
    assert unchanged == 8


def test_seed_rejects_conflicting_definition(database_session):
    definition = build_skill_definitions()[0]

    database_session.add(
        CanonicalSkill(
            **{
                **definition,
                "name": "Conflicting definition",
            }
        )
    )
    database_session.flush()

    with pytest.raises(ValueError, match="Conflicting definition"):
        seed_canonical_skills(database_session)


def test_seed_preserves_retired_status(database_session):
    seed_canonical_skills(database_session)

    skill = database_session.scalar(
        select(CanonicalSkill).where(CanonicalSkill.skill_code == "MATH-001")
    )

    skill.status = CanonicalSkillStatus.RETIRED
    database_session.flush()

    seed_canonical_skills(database_session)

    assert skill.status == CanonicalSkillStatus.RETIRED


def test_filter_by_status(database_session):
    seed_canonical_skills(database_session)

    active_skills = list_canonical_skills(
        database_session,
        skill_status=CanonicalSkillStatus.ACTIVE,
    )

    retired_skills = list_canonical_skills(
        database_session,
        skill_status=CanonicalSkillStatus.RETIRED,
    )

    assert len(active_skills) == 8
    assert retired_skills == []


def test_filter_by_subject(database_session):
    seed_canonical_skills(database_session)

    assert (
        len(
            list_canonical_skills(
                database_session,
                subject="Mathematics",
            )
        )
        == 8
    )

    assert (
        list_canonical_skills(
            database_session,
            subject="History",
        )
        == []
    )


def test_retrieve_skill(database_session):
    seed_canonical_skills(database_session)

    definition = build_skill_definitions()[0]

    skill = get_canonical_skill(
        database_session,
        definition["skill_id"],
    )

    assert skill is not None
    assert skill.skill_code == "MATH-001"


def test_retrieve_unknown_skill(database_session):
    assert (
        get_canonical_skill(
            database_session,
            uuid4(),
        )
        is None
    )


def test_catalog_ordering(database_session):
    seed_canonical_skills(database_session)

    skills = list_canonical_skills(database_session)
    codes = [skill.skill_code for skill in skills]

    assert codes == sorted(codes)
