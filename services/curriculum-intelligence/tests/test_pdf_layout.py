"""Regression tests for publisher-independent PDF extraction."""

import json
from io import BytesIO

import pytest
from reportlab.pdfgen import canvas

from app.extraction.documents import extract_document
from app.extraction.pdf_layout import extract_pdf_layout


@pytest.fixture
def mixed_content_pdf():
    """Generate a PDF containing text, tables and merged cells."""
    buffer = BytesIO()
    document = canvas.Canvas(buffer, pagesize=(612, 792))

    document.drawString(72, 720, "Curriculum introduction")

    # Table boundary.
    document.rect(72, 540, 468, 150)

    # Horizontal row boundaries.
    document.line(72, 640, 540, 640)
    document.line(72, 590, 540, 590)

    # Column boundary, excluding merged header.
    document.line(306, 540, 306, 640)

    document.drawString(84, 665, "Mathematics")

    document.drawString(84, 615, "Number Operations")
    document.drawString(318, 615, "Expressions")

    document.drawString(84, 565, "Integer Addition")
    document.drawString(318, 565, "Evaluate Expressions")

    document.drawString(72, 510, "Additional curriculum notes")

    # Empty table.
    document.rect(72, 350, 468, 80)
    document.line(306, 350, 306, 430)
    document.line(72, 390, 540, 390)

    document.showPage()

    document.drawString(72, 720, "Geometry introduction")
    document.save()

    return buffer.getvalue()


def test_table_detection(mixed_content_pdf):
    layouts = extract_pdf_layout(mixed_content_pdf)

    assert len(layouts) == 2
    assert len(layouts[0].tables) == 1
    assert layouts[1].tables == []


def test_table_cell_relationships(mixed_content_pdf):
    layouts = extract_pdf_layout(mixed_content_pdf)

    assert layouts[0].tables[0].rows == [
        ["Mathematics", None],
        ["Number Operations", "Expressions"],
        ["Integer Addition", "Evaluate Expressions"],
    ]


def test_surrounding_text_preserved(mixed_content_pdf):
    layout = extract_pdf_layout(mixed_content_pdf)[0]

    assert "Curriculum introduction" in layout.outside_table_text
    assert "Additional curriculum notes" in layout.outside_table_text


def test_table_content_excluded_from_surrounding_text(
    mixed_content_pdf,
):
    layout = extract_pdf_layout(mixed_content_pdf)[0]

    for row in layout.tables[0].rows:
        for cell in row:
            if cell:
                assert cell not in layout.outside_table_text


def test_hybrid_extraction_preserves_provenance(mixed_content_pdf):
    result = extract_document(
        mixed_content_pdf,
        "application/pdf",
    )

    assert len(result.segments) == 2

    first, second = result.segments

    assert first["segment_id"] == "page-1"
    assert first["page_number"] == 1
    assert first["reference_type"] == "page"
    assert first["extraction_method"] == "hybrid"

    assert second["segment_id"] == "page-2"
    assert second["page_number"] == 2
    assert second["extraction_method"] == "plain_text"


def test_serialized_table_matches_metadata(mixed_content_pdf):
    result = extract_document(
        mixed_content_pdf,
        "application/pdf",
    )

    segment = result.segments[0]

    serialized_table = segment["text"].split("Table 1:\n", maxsplit=1)[1]

    assert json.loads(serialized_table) == segment["tables"][0]["rows"]


def test_hybrid_text_has_no_duplicate_table_content(
    mixed_content_pdf,
):
    result = extract_document(
        mixed_content_pdf,
        "application/pdf",
    )

    assert result.text.count("Integer Addition") == 1
    assert result.text.count("Evaluate Expressions") == 1
    assert result.text.count("Curriculum introduction") == 1


def test_layout_failure_falls_back_to_plain_text(
    mixed_content_pdf,
    monkeypatch,
):
    def fail_layout(content):
        raise RuntimeError("Simulated layout extraction failure")

    monkeypatch.setattr(
        "app.extraction.documents.extract_pdf_layout",
        fail_layout,
    )

    result = extract_document(
        mixed_content_pdf,
        "application/pdf",
    )

    assert len(result.segments) == 2

    assert all(segment["extraction_method"] == "plain_text" for segment in result.segments)

    assert "Integer Addition" in result.text
    assert "Geometry introduction" in result.text


def test_extraction_is_deterministic(mixed_content_pdf):
    first = extract_document(mixed_content_pdf, "application/pdf")
    second = extract_document(mixed_content_pdf, "application/pdf")

    assert first == second
