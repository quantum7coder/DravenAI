import os
from pathlib import Path
from typing import Tuple

from ai_engine.config import config

ALLOWED_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png"}
ALLOWED_MIME_TYPES = {
    "application/pdf",
    "image/jpeg",
    "image/jpg",
    "image/png",
}

# Magic bytes signatures
SIGNATURE_PDF = b"%PDF"
SIGNATURE_JPEG = b"\xff\xd8\xff"
SIGNATURE_PNG = b"\x89PNG\r\n\x1a\n"


class IntakeValidationError(ValueError):
    """Raised when document fails security or limit intake checks."""
    pass


def validate_stored_path(stored_path: str) -> Path:
    """
    Validates that stored_path exists, is a regular file, and resides strictly inside DOCUMENT_STORAGE_DIR.
    Prevents path traversal attacks.
    """
    if not stored_path:
        raise IntakeValidationError("stored_path must not be empty.")

    target = Path(stored_path).resolve()
    base_dir = Path(config.DOCUMENT_STORAGE_DIR).resolve()

    # Verify no path traversal: target must be relative to base_dir
    try:
        target.relative_to(base_dir)
    except ValueError:
        raise IntakeValidationError(f"Path traversal detected or path outside storage directory: {stored_path}")

    if not target.exists():
        raise IntakeValidationError(f"File does not exist: {stored_path}")

    if not target.is_file():
        raise IntakeValidationError(f"Target path is not a file: {stored_path}")

    return target


def validate_file_size_and_signature(file_path: Path, mime_type: str | None = None) -> str:
    """
    Checks file size against MAX_UPLOAD_MB and validates magic bytes signature.
    Returns detected format ('pdf', 'jpeg', 'png').
    """
    size_bytes = file_path.stat().st_size
    max_bytes = config.MAX_UPLOAD_MB * 1024 * 1024
    if size_bytes > max_bytes:
        raise IntakeValidationError(f"File size {size_bytes} exceeds limit of {max_bytes} bytes ({config.MAX_UPLOAD_MB} MB).")

    if size_bytes < 4:
        raise IntakeValidationError("File is empty or too small to be valid.")

    with open(file_path, "rb") as f:
        header = f.read(16)

    if header.startswith(SIGNATURE_PDF):
        detected = "pdf"
    elif header.startswith(SIGNATURE_JPEG):
        detected = "jpeg"
    elif header.startswith(SIGNATURE_PNG):
        detected = "png"
    else:
        raise IntakeValidationError("Invalid file signature: magic bytes do not match PDF, JPEG, or PNG.")

    suffix = file_path.suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise IntakeValidationError(f"Extension '{suffix}' is not permitted.")

    if mime_type:
        mime_clean = mime_type.lower().strip()
        if mime_clean not in ALLOWED_MIME_TYPES:
            raise IntakeValidationError(f"MIME type '{mime_type}' is not allowed.")

    return detected
