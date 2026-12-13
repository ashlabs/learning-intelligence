"""Local storage and validation for curriculum documents."""

import hashlib
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

SUPPORTED_FORMATS = {
    ".pdf": "application/pdf",
    ".md": "text/markdown",
    ".txt": "text/plain",
}


class DocumentValidationError(ValueError):
    """The supplied document is invalid or unsupported."""


@dataclass(frozen=True)
class ValidatedDocument:
    """Validated document metadata."""

    original_filename: str
    media_type: str
    file_size_bytes: int
    content_hash: str


def validate_document(
    filename: str,
    content: bytes,
    max_file_size_bytes: int,
) -> ValidatedDocument:
    """Validate document format, size and basic content."""

    filename = Path(filename.replace("\\", "/")).name

    if not filename or len(filename) > 255:
        raise DocumentValidationError("Invalid filename")

    extension = Path(filename).suffix.lower()

    if extension not in SUPPORTED_FORMATS:
        raise DocumentValidationError("Unsupported document format")

    if not content:
        raise DocumentValidationError("Document is empty")

    if len(content) > max_file_size_bytes:
        raise DocumentValidationError("Document exceeds maximum file size")

    if extension == ".pdf":
        if not content.startswith(b"%PDF-"):
            raise DocumentValidationError("Invalid PDF signature")
    else:
        try:
            decoded = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise DocumentValidationError("Text documents must use UTF-8 encoding") from None

        if not decoded.strip() or "\x00" in decoded:
            raise DocumentValidationError("Invalid or empty text document")

    return ValidatedDocument(
        original_filename=filename,
        media_type=SUPPORTED_FORMATS[extension],
        file_size_bytes=len(content),
        content_hash=hashlib.sha256(content).hexdigest(),
    )


class LocalDocumentStorage:
    """Persistent filesystem-backed document storage."""

    def __init__(self, directory: str):
        self.root = Path(directory).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def resolve_path(self, storage_key: str) -> Path:
        """Resolve a storage key within the storage directory."""
        path = (self.root / storage_key).resolve()

        if path == self.root or not path.is_relative_to(self.root):
            raise ValueError("Invalid document storage key")

        return path

    def save(
        self,
        curriculum_id: UUID,
        source_id: UUID,
        content: bytes,
    ) -> str:
        """Store an immutable original document."""
        storage_key = f"{curriculum_id}/{source_id}"
        path = self.resolve_path(storage_key)

        path.parent.mkdir(parents=True, exist_ok=True)

        with path.open("xb") as file:
            file.write(content)

        return storage_key

    def read(self, storage_key: str) -> bytes:
        """Retrieve an original document."""
        return self.resolve_path(storage_key).read_bytes()

    def delete(self, storage_key: str) -> None:
        """Remove a stored document."""
        self.resolve_path(storage_key).unlink(missing_ok=True)
