import io
import uuid
import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.document import Document, DocumentStatus
from app.services.ingestion import ingestion_service


@pytest.mark.asyncio
async def test_search_documents_endpoint(client: AsyncClient, db_session: AsyncSession, tmp_path):
    # Setup document content
    content = "Hotel reservation confirmed at Grand Resort for December 15-18, 2026. Booking ref: RES-7890."
    doc_file = tmp_path / "hotel_reservation.txt"
    doc_file.write_text(content, encoding="utf-8")

    doc_id = uuid.uuid4()
    user_id = uuid.uuid4()

    doc = Document(
        id=doc_id,
        user_id=user_id,
        filename="hotel_reservation.txt",
        stored_path=str(doc_file),
        mime_type="text/plain",
        file_size=len(content.encode("utf-8")),
        status=DocumentStatus.UPLOADED,
    )
    db_session.add(doc)
    await db_session.commit()

    # Ingest document
    await ingestion_service.process_document(doc_id, db_session)

    # Perform search via HTTP endpoint
    search_payload = {
        "query": "hotel reservation Grand Resort",
        "mode": "hybrid",
        "top_k": 3,
        "document_ids": [str(doc_id)],
    }
    headers = {"X-User-ID": str(user_id)}

    response = await client.post("/api/v1/search/documents", json=search_payload, headers=headers)
    assert response.status_code == 200

    data = response.json()
    assert data["query"] == "hotel reservation Grand Resort"
    assert data["retrieval_method"] == "hybrid"
    assert data["insufficient_evidence"] is False
    assert len(data["citations"]) > 0
    assert data["citations"][0]["document_id"] == str(doc_id)
