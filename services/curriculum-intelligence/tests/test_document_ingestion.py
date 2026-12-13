"""Tests for document validation, storage and extraction."""

import hashlib
from io import BytesIO
from uuid import uuid4

import pytest
from pypdf import PdfWriter
from reportlab.pdfgen import canvas

from app.extraction.documents import (
    DocumentExtractionError,
    extract_document,
)
from app.storage.documents import (
    DocumentValidationError,
    LocalDocumentStorage,
    validate_document,
)

MAX_FILE_SIZE = 20 * 1024 * 1024


@pytest.mark.parametrize(
    ("filename", "media_type"),
    [
        ("syllabus.md", "text/markdown"),
        ("syllabus.txt", "text/plain"),
        ("syllabus.TXT", "text/plain"),
    ],
)
def test_supported_text_formats(filename, media_type):
    content = b"Grade 7 Mathematics"

    result = validate_document(filename, content, MAX_FILE_SIZE)

    assert result.media_type == media_type
    assert result.file_size_bytes == len(content)
    assert result.content_hash == hashlib.sha256(content).hexdigest()


@pytest.mark.parametrize(
    ("filename", "content"),
    [
        ("syllabus.docx", b"Document"),
        ("syllabus.md", b""),
        ("syllabus.txt", b"   "),
        ("syllabus.txt", b"\xff\xfe"),
        ("syllabus.txt", b"Text\x00"),
        ("syllabus.pdf", b"Invalid PDF"),
        ("", b"Document"),
    ],
)
def test_invalid_documents(filename, content):
    with pytest.raises(DocumentValidationError):
        validate_document(filename, content, MAX_FILE_SIZE)


def test_reject_oversized_document():
    with pytest.raises(DocumentValidationError):
        validate_document("syllabus.txt", b"12345", 4)


def test_sanitize_filename():
    result = validate_document(
        "../../syllabus.md",
        b"Mathematics",
        MAX_FILE_SIZE,
    )

    assert result.original_filename == "syllabus.md"


def test_document_storage_lifecycle(tmp_path):
    storage = LocalDocumentStorage(str(tmp_path))
    content = b"Original syllabus"

    key = storage.save(uuid4(), uuid4(), content)

    assert storage.read(key) == content

    storage.delete(key)

    assert not storage.resolve_path(key).exists()


def test_original_document_is_immutable(tmp_path):
    storage = LocalDocumentStorage(str(tmp_path))

    curriculum_id = uuid4()
    source_id = uuid4()

    key = storage.save(curriculum_id, source_id, b"Original")

    with pytest.raises(FileExistsError):
        storage.save(curriculum_id, source_id, b"Modified")

    assert storage.read(key) == b"Original"


def test_reject_storage_path_traversal(tmp_path):
    storage = LocalDocumentStorage(str(tmp_path))

    with pytest.raises(ValueError):
        storage.resolve_path("../outside.txt")


def test_plain_text_line_provenance():
    result = extract_document(
        b"First line\n\nThird line",
        "text/plain",
    )

    assert len(result.segments) == 2
    assert result.segments[0]["start_line"] == 1
    assert result.segments[1]["start_line"] == 3


def test_markdown_heading_provenance():
    result = extract_document(
        b"# Mathematics\n\n## Fractions\nAddition",
        "text/markdown",
    )

    assert len(result.segments) == 3
    assert result.segments[-1]["start_line"] == 4
    assert result.segments[-1]["heading_path"] == [
        "Mathematics",
        "Fractions",
    ]


def test_markdown_heading_hierarchy_reset():
    result = extract_document(
        b"# Mathematics\n## Integers\n### Addition\n## Fractions\nDivision",
        "text/markdown",
    )

    assert result.segments[-1]["heading_path"] == [
        "Mathematics",
        "Fractions",
    ]


def test_pdf_page_provenance():
    buffer = BytesIO()
    document = canvas.Canvas(buffer)

    document.drawString(72, 720, "Integer operations")
    document.showPage()

    document.drawString(72, 720, "Fraction operations")
    document.save()

    result = extract_document(
        buffer.getvalue(),
        "application/pdf",
    )

    assert len(result.segments) == 2
    assert result.segments[0]["page_number"] == 1
    assert result.segments[1]["page_number"] == 2
    assert "Integer operations" in result.text
    assert "Fraction operations" in result.text


def test_pdf_without_extractable_text():
    buffer = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=612, height=792)
    writer.write(buffer)

    with pytest.raises(DocumentExtractionError):
        extract_document(buffer.getvalue(), "application/pdf")


def test_invalid_pdf():
    with pytest.raises(DocumentExtractionError):
        extract_document(b"%PDF-invalid", "application/pdf")


def test_empty_text_extraction():
    with pytest.raises(DocumentExtractionError):
        extract_document(b" \n ", "text/plain")


def test_unsupported_media_type():
    with pytest.raises(DocumentExtractionError):
        extract_document(
            b"Document",
            "application/octet-stream",
        )
