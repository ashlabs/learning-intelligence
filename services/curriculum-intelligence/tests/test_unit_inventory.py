"""Tests for unit-level inventory validation."""

from dataclasses import replace

import pytest

from app.extraction.fragment_normalization import NormalizedFragment
from app.generation.unit_inventory import (
    reconcile_unit_inventory,
    reconcile_unit_inventory_with_evidence,
    validate_unit_inventory,
)
from app.generation.validation import CurriculumValidationError
from app.schemas.curriculum_hierarchy import CurriculumUnitGroup
from app.schemas.curriculum_inventory import (
    FragmentDisposition,
    InventoryUnit,
)


@pytest.fixture
def example():
    unit = CurriculumUnitGroup(
        title="Number Operations",
        derivation="explicit",
        heading_fragment_ids=["h1"],
        content_fragment_ids=["c1"],
    )

    fragments = [
        NormalizedFragment(
            fragment_id=identifier,
            source_segment_id="page-1",
            text=text,
            raw_fragment_ids=(identifier,),
            table_number=None,
            row_number=None,
            column_number=None,
        )
        for identifier, text in [
            ("h1", "Number Operations"),
            ("c1", "Addition of integers"),
        ]
    ]

    dispositions = [
        FragmentDisposition(
            fragment_id=identifier,
            classification=classification,
            rationale="Reference classification",
        )
        for identifier, classification in [
            ("h1", "structural_heading"),
            ("c1", "educational_concept"),
        ]
    ]

    inventory = InventoryUnit.model_validate(
        {
            "title": "Number Operations",
            "description": "Integer operations",
            "derivation": "explicit",
            "source_segment_ids": ["page-1"],
            "source_fragment_ids": ["h1"],
            "topics": [
                {
                    "title": "Integer Addition",
                    "description": "Addition of integers",
                    "derivation": "inferred",
                    "source_segment_ids": ["page-1"],
                    "source_fragment_ids": ["c1"],
                    "concepts": [
                        {
                            "text": "Addition of integers",
                            "source_segment_id": "page-1",
                            "source_fragment_ids": ["c1"],
                        }
                    ],
                }
            ],
        }
    )

    return inventory, unit, fragments, dispositions


def test_valid_inventory(example):
    validate_unit_inventory(*example)


def test_changed_title_rejected(example):
    example[0].title = "Geometry"

    with pytest.raises(
        CurriculumValidationError,
        match="Unit title changed",
    ):
        validate_unit_inventory(*example)


def test_missing_concept_evidence_rejected(example):
    example[0].topics[0].concepts[0].source_fragment_ids = []

    with pytest.raises(CurriculumValidationError):
        validate_unit_inventory(*example)


def test_cross_unit_evidence_rejected(example):
    example[0].topics[0].concepts[0].source_fragment_ids = ["another-unit-concept"]

    with pytest.raises(CurriculumValidationError):
        validate_unit_inventory(*example)


def test_missing_heading_rejected(example):
    example[0].source_fragment_ids = []

    with pytest.raises(CurriculumValidationError):
        validate_unit_inventory(*example)


def test_changed_derivation_rejected(example):
    example[0].derivation = "inferred"

    with pytest.raises(
        CurriculumValidationError,
        match="Unit derivation changed",
    ):
        validate_unit_inventory(*example)


def test_global_inventory_assembly(example):
    from app.generation.inventory_assembly import assemble_inventory
    from app.schemas.curriculum_hierarchy import CurriculumHierarchy

    inventory_unit, group, fragments, dispositions = example

    hierarchy = CurriculumHierarchy(
        units=[group],
        rejected_headings=[],
        shared_context_fragment_ids=[],
    )

    result = assemble_inventory(
        hierarchy,
        [inventory_unit],
        fragments,
        dispositions,
    )

    assert result.units == [inventory_unit]
    assert result.fragment_dispositions == dispositions


def test_missing_inventory_unit_rejected(example):
    from app.generation.inventory_assembly import assemble_inventory
    from app.schemas.curriculum_hierarchy import CurriculumHierarchy

    _, group, fragments, dispositions = example

    hierarchy = CurriculumHierarchy(
        units=[group],
        rejected_headings=[],
        shared_context_fragment_ids=[],
    )

    with pytest.raises(
        CurriculumValidationError,
        match="Inventory unit count",
    ):
        assemble_inventory(
            hierarchy,
            [],
            fragments,
            dispositions,
        )


def test_rejected_heading_accounted_for(example):
    from app.generation.inventory_assembly import assemble_inventory
    from app.schemas.curriculum_hierarchy import CurriculumHierarchy

    inventory_unit, group, fragments, dispositions = example

    fragments.append(
        NormalizedFragment(
            fragment_id="h2",
            source_segment_id="page-1",
            text="Course Description",
            raw_fragment_ids=("h2",),
            table_number=None,
            row_number=None,
            column_number=None,
        )
    )

    dispositions.append(
        FragmentDisposition(
            fragment_id="h2",
            classification="structural_heading",
            rationale="Initial classification",
        )
    )

    hierarchy = CurriculumHierarchy.model_validate(
        {
            "units": [group.model_dump()],
            "rejected_headings": [
                {
                    "fragment_id": "h2",
                    "rationale": "Document section label",
                }
            ],
            "shared_context_fragment_ids": [],
        }
    )

    result = assemble_inventory(
        hierarchy,
        [inventory_unit],
        fragments,
        dispositions,
    )

    assert len(result.fragment_dispositions) == 3
    assert result.fragment_dispositions[-1].classification == ("structural_heading")


def test_restore_missing_unit_heading(example):
    inventory, group, fragments, dispositions = example
    inventory.source_fragment_ids = []

    corrected, corrections = reconcile_unit_inventory(inventory, group)

    assert corrected.source_fragment_ids == ["h1"]
    assert inventory.source_fragment_ids == []
    assert corrections[0]["type"] == "unit_heading_evidence_restored"

    validate_unit_inventory(corrected, group, fragments, dispositions)


def test_synchronize_scope_constraints(example):
    inventory, group, fragments, dispositions = example

    concept = inventory.topics[0].concepts[0]
    restriction = "Positive integers only"

    data = inventory.model_dump()
    data["topics"][0]["concepts"][0]["scope_restrictions"] = [
        {
            "text": restriction,
            "source_fragment_ids": ["c1"],
        }
    ]

    inventory = InventoryUnit.model_validate(data)

    corrected, corrections = reconcile_unit_inventory(inventory, group)

    assert corrected.topics[0].concepts[0].scope_constraints == [restriction]
    assert concept.scope_constraints == []
    assert corrections[0]["type"] == "scope_constraints_synchronized"

    validate_unit_inventory(corrected, group, fragments, dispositions)


def test_unsupported_scope_constraint_rejected(example):
    inventory, group, fragments, dispositions = example

    inventory.topics[0].concepts[0].scope_constraints = ["Unsupported restriction"]

    corrected, corrections = reconcile_unit_inventory(inventory, group)

    assert corrections == []

    with pytest.raises(
        CurriculumValidationError,
        match="Inconsistent scope restrictions",
    ):
        validate_unit_inventory(corrected, group, fragments, dispositions)


def test_chapter_heading_as_concept(example):
    inventory, group, fragments, dispositions = example

    dispositions[1].classification = "structural_heading"
    inventory.topics[0].source_fragment_ids = []

    validate_unit_inventory(inventory, group, fragments, dispositions)


@pytest.mark.parametrize("attach_to_concept", [True, False])
def test_parent_scope_evidence(example, attach_to_concept):
    inventory, group, fragments, dispositions = example

    fragments.append(
        NormalizedFragment(
            fragment_id="s1",
            source_segment_id="page-1",
            text="Positive integers only",
            raw_fragment_ids=("s1",),
            table_number=None,
            row_number=None,
            column_number=None,
        )
    )

    dispositions.append(
        FragmentDisposition(
            fragment_id="s1",
            classification="scope_restriction",
            rationale="Explicit scope restriction",
        )
    )

    group.content_fragment_ids.append("s1")
    inventory.source_fragment_ids.append("s1")
    inventory.topics[0].source_fragment_ids.append("s1")

    if attach_to_concept:
        data = inventory.model_dump()
        data["topics"][0]["concepts"][0]["scope_restrictions"] = [
            {
                "text": "Positive integers only",
                "source_fragment_ids": ["s1"],
            }
        ]

        inventory = InventoryUnit.model_validate(data)
        corrected, _ = reconcile_unit_inventory(inventory, group)

        validate_unit_inventory(corrected, group, fragments, dispositions)
    else:
        with pytest.raises(
            CurriculumValidationError,
            match="Uncovered scope_restriction",
        ):
            validate_unit_inventory(inventory, group, fragments, dispositions)


def test_reconciliation_is_idempotent(example):
    inventory, group, _, _ = example
    inventory.source_fragment_ids = []

    corrected, first_corrections = reconcile_unit_inventory(inventory, group)
    repeated, second_corrections = reconcile_unit_inventory(corrected, group)

    assert first_corrections
    assert second_corrections == []
    assert repeated == corrected


@pytest.fixture
def separate_segment_evidence(example):
    inventory, group, fragments, dispositions = example

    fragments[0] = replace(fragments[0], source_segment_id="line-3")

    fragments[1] = replace(fragments[1], source_segment_id="line-6")

    fragments.append(
        replace(
            fragments[0],
            fragment_id="h2",
            source_segment_id="line-5",
            text="Integers",
            raw_fragment_ids=("h2",),
        )
    )

    dispositions.append(
        FragmentDisposition(
            fragment_id="h2",
            classification="structural_heading",
            rationale="Explicit topic heading",
        )
    )

    group.content_fragment_ids.append("h2")

    inventory.source_segment_ids = ["line-3"]

    topic = inventory.topics[0]
    topic.title = "Integers"
    topic.derivation = "explicit"
    topic.source_segment_ids = ["line-5"]
    topic.source_fragment_ids = []
    topic.concepts[0].source_segment_id = "line-6"

    return inventory, group, fragments, dispositions


def test_reconcile_separate_segment_references(separate_segment_evidence):
    inventory, group, fragments, dispositions = separate_segment_evidence

    with pytest.raises(CurriculumValidationError):
        validate_unit_inventory(*separate_segment_evidence)

    corrected, corrections = reconcile_unit_inventory_with_evidence(*separate_segment_evidence)

    assert corrected.source_segment_ids == ["line-3", "line-5", "line-6"]

    assert corrected.topics[0].source_segment_ids == ["line-5", "line-6"]

    assert corrected.topics[0].source_fragment_ids == ["h2"]
    assert inventory.source_segment_ids == ["line-3"]
    assert corrections

    validate_unit_inventory(corrected, group, fragments, dispositions)

    repeated, repeated_corrections = reconcile_unit_inventory_with_evidence(
        corrected, group, fragments, dispositions
    )

    assert repeated == corrected
    assert repeated_corrections == []


def test_unknown_segment_not_reconciled(separate_segment_evidence):
    inventory, group, fragments, dispositions = separate_segment_evidence

    inventory.topics[0].source_segment_ids.append("unknown-segment")

    corrected, _ = reconcile_unit_inventory_with_evidence(*separate_segment_evidence)

    assert "unknown-segment" in corrected.topics[0].source_segment_ids
    assert "unknown-segment" not in corrected.source_segment_ids

    with pytest.raises(CurriculumValidationError):
        validate_unit_inventory(corrected, group, fragments, dispositions)


def test_ambiguous_heading_not_reconciled(separate_segment_evidence):
    _, group, fragments, dispositions = separate_segment_evidence

    fragments.append(
        replace(
            fragments[-1],
            fragment_id="h3",
            text="Other heading",
            raw_fragment_ids=("h3",),
        )
    )

    dispositions.append(
        FragmentDisposition(
            fragment_id="h3",
            classification="structural_heading",
            rationale="Another heading in the same segment",
        )
    )

    group.content_fragment_ids.append("h3")

    corrected, _ = reconcile_unit_inventory_with_evidence(*separate_segment_evidence)

    assert corrected.topics[0].source_fragment_ids == []

    with pytest.raises(CurriculumValidationError):
        validate_unit_inventory(corrected, group, fragments, dispositions)


def test_restore_missing_concept_fragment(separate_segment_evidence):
    inventory, group, fragments, dispositions = separate_segment_evidence

    inventory.topics[0].concepts[0].source_fragment_ids = []

    corrected, corrections = reconcile_unit_inventory_with_evidence(*separate_segment_evidence)

    assert corrected.topics[0].concepts[0].source_fragment_ids == ["c1"]

    assert any(
        correction["type"] == "concept_fragment_evidence_restored" for correction in corrections
    )

    validate_unit_inventory(corrected, group, fragments, dispositions)


def test_unmatched_concept_not_reconciled(separate_segment_evidence):
    inventory, group, fragments, dispositions = separate_segment_evidence

    concept = inventory.topics[0].concepts[0]
    concept.text = "Unsupported educational concept"
    concept.source_fragment_ids = []

    corrected, _ = reconcile_unit_inventory_with_evidence(*separate_segment_evidence)

    assert corrected.topics[0].concepts[0].source_fragment_ids == []

    with pytest.raises(
        CurriculumValidationError,
        match="Concept missing fragment evidence",
    ):
        validate_unit_inventory(corrected, group, fragments, dispositions)
