import logging
import uuid
from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user_id, get_db
from app.db.session import AsyncSessionLocal
from app.models.document import Document, DocumentStatus
from app.models.extraction import DocumentExtraction
from app.schemas.document import (
    DocumentExtractionResponse,
    DocumentStatusResponse,
    DocumentUploadResponse,
)
from app.services.ingestion import ingestion_service
from app.services.storage import storage_service

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/documents", tags=["documents"])


async def _run_background_ingestion(document_id: uuid.UUID) -> None:
    """Async background worker task to run ingestion pipeline."""
    async with AsyncSessionLocal() as session:
        try:
            await ingestion_service.process_document(document_id, session)
        except Exception as exc:
            logger.error(f"Background ingestion failed for {document_id}: {exc}")


@router.post(
    "/upload",
    response_model=DocumentUploadResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Upload a document and trigger ingestion",
)
async def upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    user_id: uuid.UUID = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
) -> DocumentUploadResponse:
    """Receives a document file, validates size & MIME type, writes securely to disk,
    records the document with status 'uploaded', and triggers background ingestion.
    """
    document_id = uuid.uuid4()

    # 1. Save uploaded file to disk
    stored_path, file_size = await storage_service.save_upload_file(file, document_id)

    # 2. Persist document entry
    doc = Document(
        id=document_id,
        user_id=user_id,
        filename=file.filename or "unknown_file",
        stored_path=str(stored_path),
        mime_type=file.content_type or "application/octet-stream",
        file_size=file_size,
        status=DocumentStatus.UPLOADED,
    )
    db.add(doc)
    await db.commit()
    await db.refresh(doc)

    # 3. Dispatch background ingestion pipeline
    background_tasks.add_task(_run_background_ingestion, document_id)

    return DocumentUploadResponse.model_validate(doc)


@router.get(
    "/{document_id}/status",
    response_model=DocumentStatusResponse,
    summary="Get document processing status",
)
async def get_document_status(
    document_id: uuid.UUID,
    user_id: uuid.UUID = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
) -> DocumentStatusResponse:
    """Returns the current ingestion lifecycle status of a document."""
    stmt = select(Document).where(Document.id == document_id, Document.user_id == user_id)
    res = await db.execute(stmt)
    doc = res.scalar_one_or_none()
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document {document_id} not found.",
        )
    return DocumentStatusResponse.model_validate(doc)


@router.get(
    "/{document_id}/extraction",
    response_model=DocumentExtractionResponse,
    summary="Get structured extraction data for a document",
)
async def get_document_extraction(
    document_id: uuid.UUID,
    user_id: uuid.UUID = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
) -> DocumentExtractionResponse:
    """Returns the structured JSON extraction and confidence results."""
    # Verify ownership
    doc_stmt = select(Document).where(Document.id == document_id, Document.user_id == user_id)
    doc_res = await db.execute(doc_stmt)
    if not doc_res.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document {document_id} not found.",
        )

    stmt = select(DocumentExtraction).where(DocumentExtraction.document_id == document_id)
    res = await db.execute(stmt)
    extraction = res.scalar_one_or_none()
    if not extraction:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No extraction found for document {document_id}. It may still be processing.",
        )
    return DocumentExtractionResponse.model_validate(extraction)
