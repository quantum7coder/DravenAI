import logging
import uuid
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ai_engine.api import build_document_index, extract_document
from app.models.chunk import DocumentChunk
from app.models.document import Document, DocumentStatus
from app.models.extraction import DocumentExtraction

logger = logging.getLogger(__name__)


class IngestionService:
    @staticmethod
    async def process_document(document_id: uuid.UUID, db: AsyncSession) -> Document:
        """Execute document intelligence, extraction, and chunk indexing.
        Stateless ai_engine processes data; backend persists into database idempotently.
        """
        # 1. Fetch document record
        stmt = select(Document).where(Document.id == document_id)
        result = await db.execute(stmt)
        doc = result.scalar_one_or_none()
        if not doc:
            logger.error(f"Ingestion failed: Document {document_id} not found in database.")
            raise ValueError(f"Document {document_id} not found")

        # 2. Transition status to processing
        doc.status = DocumentStatus.PROCESSING
        doc.error_message = None
        await db.commit()
        await db.refresh(doc)

        try:
            # 3. Call ai_engine.api.extract_document
            extraction_res = extract_document(
                document_id=doc.id,
                stored_path=doc.stored_path,
                mime_type=doc.mime_type,
            )

            # 4. Call ai_engine.api.build_document_index
            index_res = build_document_index(
                document_id=doc.id,
                pages=extraction_res.pages,
                user_id=doc.user_id,
                original_name=doc.filename,
                compute_embeddings=True,
            )

            # 5. Idempotent persistence of extractions: delete prior extraction if present
            await db.execute(
                delete(DocumentExtraction).where(DocumentExtraction.document_id == doc.id)
            )
            extraction_entry = DocumentExtraction(
                id=uuid.uuid4(),
                document_id=doc.id,
                document_type=extraction_res.document_type,
                extracted_json=extraction_res.extracted_json,
                overall_confidence=extraction_res.confidence,
                needs_review=extraction_res.needs_review,
                source_references=extraction_res.source_references,
            )
            db.add(extraction_entry)

            # 6. Idempotent persistence of chunks: delete prior chunks for this doc
            await db.execute(
                delete(DocumentChunk).where(DocumentChunk.document_id == doc.id)
            )

            for chunk_item in index_res.chunks:
                chunk_entry = DocumentChunk(
                    id=uuid.uuid4(),
                    document_id=doc.id,
                    user_id=doc.user_id,
                    chunk_index=chunk_item.chunk_index,
                    chunk_text=chunk_item.chunk_text,
                    page_start=chunk_item.page_start,
                    page_end=chunk_item.page_end,
                    token_count=chunk_item.token_count,
                    extraction_version=chunk_item.extraction_version,
                    search_vector=chunk_item.chunk_text,  # text representation for FTS
                    embedding=chunk_item.embedding,
                )
                db.add(chunk_entry)

            # 7. Update document status
            if extraction_res.needs_review:
                doc.status = DocumentStatus.NEEDS_REVIEW
            else:
                doc.status = DocumentStatus.PROCESSED

            await db.commit()
            await db.refresh(doc)
            logger.info(f"Ingestion successful for document {document_id}. Status: {doc.status}")
            return doc

        except Exception as exc:
            await db.rollback()
            logger.exception(f"Ingestion pipeline failed for document {document_id}: {exc}")
            doc.status = DocumentStatus.FAILED
            doc.error_message = str(exc)
            await db.commit()
            await db.refresh(doc)
            raise


ingestion_service = IngestionService()
