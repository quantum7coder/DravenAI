import io
from pathlib import Path
from typing import List
from PIL import Image
import pymupdf as fitz  # PyMuPDF

from ai_engine.config import config
from ai_engine.schemas.common import PageText
from ai_engine.parsing.limits import (
    validate_stored_path,
    validate_file_size_and_signature,
    IntakeValidationError,
)
from ai_engine.parsing.normalize import normalize_whitespace
from ai_engine.parsing.ocr import ocr_image


def parse_document(stored_path: str, mime_type: str | None = None) -> List[PageText]:
    """
    Parses a PDF or image into a list of PageText items.
    1. Validates intake limits, page count, and signatures defensively.
    2. Digital PDF -> PyMuPDF per-page extraction.
    3. If page text is < MIN_PAGE_CHARS_FOR_OCR (or image-only) -> render at OCR_RENDER_DPI -> EasyOCR on CPU.
    4. Image files (JPG/PNG) -> EasyOCR directly.
    5. Normalizes whitespace and records method + confidence.
    """
    file_path = validate_stored_path(stored_path)
    file_type = validate_file_size_and_signature(file_path, mime_type)

    pages: List[PageText] = []

    if file_type == "pdf":
        doc = fitz.open(file_path)
        try:
            total_pages = len(doc)
            if total_pages > config.MAX_PDF_PAGES:
                raise IntakeValidationError(
                    f"PDF page count {total_pages} exceeds maximum allowed limit of {config.MAX_PDF_PAGES} pages."
                )
            if total_pages == 0:
                raise IntakeValidationError("PDF has 0 pages.")

            for page_idx in range(total_pages):
                page_num = page_idx + 1
                page = doc[page_idx]

                # Extract digital text
                raw_text = page.get_text("text") or ""
                cleaned_text = normalize_whitespace(raw_text)

                if len(cleaned_text) >= config.MIN_PAGE_CHARS_FOR_OCR:
                    # Good digital text found
                    pages.append(
                        PageText(
                            page=page_num,
                            text=cleaned_text,
                            method="pymupdf",
                            ocr_confidence=None,
                        )
                    )
                else:
                    # Text empty or too short -> render page bitmap & OCR
                    zoom = config.OCR_RENDER_DPI / 72.0
                    mat = fitz.Matrix(zoom, zoom)
                    pix = page.get_pixmap(matrix=mat, alpha=False)
                    img_bytes = pix.tobytes("png")
                    del pix  # Free bitmap immediately

                    with Image.open(io.BytesIO(img_bytes)) as pil_img:
                        ocr_text, ocr_conf = ocr_image(pil_img)

                    cleaned_ocr = normalize_whitespace(ocr_text)
                    pages.append(
                        PageText(
                            page=page_num,
                            text=cleaned_ocr,
                            method="ocr",
                            ocr_confidence=ocr_conf,
                        )
                    )
        finally:
            doc.close()

    elif file_type in ("jpeg", "png"):
        with Image.open(file_path) as pil_img:
            ocr_text, ocr_conf = ocr_image(pil_img)
        cleaned_text = normalize_whitespace(ocr_text)
        pages.append(
            PageText(
                page=1,
                text=cleaned_text,
                method="ocr",
                ocr_confidence=ocr_conf,
            )
        )

    return pages
