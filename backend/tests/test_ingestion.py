from pathlib import Path
import uuid
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.chunk import DocumentChunk
from app.models.document import Document, DocumentStatus
from app.models.extraction import DocumentExtraction
from app.services.ingestion import ingestion_service


@pytest.mark.asyncio
async def test_ingestion_pipeline_end_to_end(db_session: AsyncSession, tmp_path: Path):
    # 1. Create a mock document file on disk
    bill_content = (
        "Electric Utility Corporation\n"
        "Customer: Jane Doe\n"
        "Account Number: 11223344\n"
        "Billing Period: October 2026\n"
        "Total Amount Due: $85.40\n"
        "Due Date: November 20, 2026"
    )
    doc_file = tmp_path / "mock_bill.txt"
    doc_file.write_text(bill_content, encoding="utf-8")

    doc_id = uuid.uuid4()
    user_id = uuid.uuid4()

    doc = Document(
        id=doc_id,
        user_id=user_id,
        filename="mock_bill.txt",
        stored_path=str(doc_file),
        mime_type="text/plain",
        file_size=len(bill_content.encode("utf-8")),
        status=DocumentStatus.UPLOADED,
    )
    db_session.add(doc)
    await db_session.commit()

    # 2. Run ingestion pipeline
    processed_doc = await ingestion_service.process_document(doc_id, db_session)
    assert processed_doc.status == DocumentStatus.PROCESSED
    assert processed_doc.error_message is None

    # 3. Verify DocumentExtraction record
    extract_stmt = select(DocumentExtraction).where(DocumentExtraction.document_id == doc_id)
    extract_res = await db_session.execute(extract_stmt)
    extraction = extract_res.scalar_one_or_none()
    assert extraction is not None
    assert extraction.document_type == "utility_bill"
    assert extraction.needs_review is False
    assert extraction.overall_confidence > 0.0

    # 4. Verify DocumentChunk records
    chunks_stmt = select(DocumentChunk).where(DocumentChunk.document_id == doc_id)
    chunks_res = await db_session.execute(chunks_stmt)
    chunks = chunks_res.scalars().all()
    assert len(chunks) > 0
    assert chunks[0].user_id == user_id
    assert chunks[0].chunk_text != ""

    # 5. Test idempotency: re-running ingestion does not create duplicate extractions or chunks
    reprocessed_doc = await ingestion_service.process_document(doc_id, db_session)
    assert reprocessed_doc.status == DocumentStatus.PROCESSED

    extract_count = (await db_session.execute(extract_stmt)).scalars().all()
    assert len(extract_count) == 1

    chunks_after = (await db_session.execute(chunks_stmt)).scalars().all()
    assert len(chunks_after) == len(chunks)
