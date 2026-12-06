import os
import pytest
from pathlib import Path
import pymupdf as fitz  # PyMuPDF
from PIL import Image

from ai_engine.config import config
from ai_engine.parsing.limits import (
    validate_stored_path,
    validate_file_size_and_signature,
    IntakeValidationError,
)
from ai_engine.parsing.normalize import normalize_whitespace
from ai_engine.parsing.pdf_parser import parse_document


def test_normalize_whitespace():
    raw = "  Hello   world \t from   document!\r\n\r\n\n\nNext line   "
    clean = normalize_whitespace(raw)
    assert clean == "Hello world from document!\n\nNext line"


def test_validate_limits_path_traversal(tmp_path):
    # Set document storage dir to tmp_path
    config.DOCUMENT_STORAGE_DIR = str(tmp_path)

    outside_file = tmp_path.parent / "outside.pdf"
    outside_file.write_bytes(b"%PDF-1.4 test")

    with pytest.raises(IntakeValidationError, match="Path traversal detected"):
        validate_stored_path(str(outside_file))


def test_validate_signature(tmp_path):
    config.DOCUMENT_STORAGE_DIR = str(tmp_path)
    bad_file = tmp_path / "fake.pdf"
    bad_file.write_bytes(b"NOT A REAL PDF HEADER")

    with pytest.raises(IntakeValidationError, match="Invalid file signature"):
        validate_file_size_and_signature(bad_file)


def test_parse_digital_pdf(tmp_path):
    config.DOCUMENT_STORAGE_DIR = str(tmp_path)
    pdf_path = tmp_path / "digital.pdf"

    # Create digital PDF with PyMuPDF
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((50, 50), "Electricity Bill\nAccount: 12345678\nTotal Due: Rs 1500.00\nDue Date: 2026-12-15")
    doc.save(str(pdf_path))
    doc.close()

    pages = parse_document(str(pdf_path), "application/pdf")
    assert len(pages) == 1
    assert pages[0].method == "pymupdf"
    assert pages[0].ocr_confidence is None
    assert "Electricity Bill" in pages[0].text
    assert "Due Date: 2026-12-15" in pages[0].text


def test_max_pages_limit(tmp_path):
    config.DOCUMENT_STORAGE_DIR = str(tmp_path)
    config.MAX_PDF_PAGES = 2
    pdf_path = tmp_path / "multi_page.pdf"

    doc = fitz.open()
    for _ in range(3):
        p = doc.new_page()
        p.insert_text((50, 50), "Page text sample content here")
    doc.save(str(pdf_path))
    doc.close()

    with pytest.raises(IntakeValidationError, match="exceeds maximum allowed limit"):
        parse_document(str(pdf_path), "application/pdf")

    # Reset config
    config.MAX_PDF_PAGES = 30
