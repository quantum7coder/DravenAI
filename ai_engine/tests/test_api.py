import uuid
import pymupdf as fitz  # PyMuPDF
import pytest
from ai_engine.config import config
from ai_engine.schemas.search import DocumentSearchRequest
from ai_engine.api import (
    extract_document,
    build_document_index,
    search_documents,
    get_extraction,
    delete_document_index,
)


def test_api_end_to_end_flow(tmp_path):
    config.DOCUMENT_STORAGE_DIR = str(tmp_path)
    pdf_path = tmp_path / "utility_bill.pdf"

    # Create test PDF
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text(
        (50, 50),
        "Reliance Power Electricity Bill\nConsumer No: 9988776655\nBill Date: 10 Nov 2026\nDue Date: 25 Nov 2026\nTotal Amount Due: Rs 2150.00",
    )
    doc.save(str(pdf_path))
    doc.close()

    doc_id = uuid.uuid4()
    user_id = uuid.uuid4()

    # 1. extract_document
    result = extract_document(
        document_id=doc_id,
        stored_path=str(pdf_path),
        mime_type="application/pdf",
    )
    assert result.document_id == doc_id
    assert result.document_type.value == "electricity_bill"
    assert "amount" in result.fields
    assert float(result.fields["amount"].value) == 2150.0
    assert result.fields["due_date"].value == "2026-11-25"

    # 2. get_extraction
    cached = get_extraction(doc_id)
    assert cached is not None
    assert cached.document_id == doc_id

    # 3. build_document_index
    from ai_engine.parsing.pdf_parser import parse_document
    pages = parse_document(str(pdf_path), "application/pdf")
    index_res = build_document_index(
        document_id=doc_id,
        pages=pages,
        user_id=user_id,
        original_name="utility_bill.pdf",
        compute_embeddings=True,
    )
    assert index_res.total_chunks >= 1

    # 4. search_documents (hybrid)
    search_req = DocumentSearchRequest(
        query="Reliance electricity due date",
        mode="hybrid",
        top_k=3,
    )
    search_res = search_documents(user_id=user_id, request=search_req)
    assert search_res.insufficient_evidence is False
    assert len(search_res.results) > 0
    assert search_res.results[0].document_id == doc_id

    # 5. delete_document_index
    delete_document_index(doc_id)
    assert get_extraction(doc_id) is None
