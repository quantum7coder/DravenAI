import logging
from typing import List, Optional
from uuid import UUID

from ai_engine.config import config
from ai_engine.schemas.common import PageText
from ai_engine.schemas.search import DocumentChunk, IndexBuildResult
from ai_engine.indexing.chunker import chunk_document_pages
from ai_engine.indexing.embedder import embed_texts

logger = logging.getLogger(__name__)


def build_document_chunks_and_embeddings(
    document_id: UUID,
    pages: List[PageText],
    user_id: Optional[UUID] = None,
    original_name: Optional[str] = None,
    compute_embeddings: bool = True,
) -> IndexBuildResult:
    """
    Builds chunks and computes embeddings for a document's extracted pages.
    Enforces idempotency and versioning.
    Returns IndexBuildResult (chunks + embeddings for backend persistence).
    """
    chunks = chunk_document_pages(
        document_id=document_id,
        pages=pages,
        user_id=user_id,
        original_name=original_name,
        extraction_version=config.EXTRACTION_SCHEMA_VERSION,
    )

    if compute_embeddings and chunks:
        texts = [c.chunk_text for c in chunks]
        embeddings = embed_texts(texts)
        for chunk, emb in zip(chunks, embeddings):
            chunk.embedding = emb

    total_tokens = sum(c.token_count for c in chunks)

    return IndexBuildResult(
        document_id=document_id,
        chunks=chunks,
        total_chunks=len(chunks),
        total_tokens=total_tokens,
        extraction_version=config.EXTRACTION_SCHEMA_VERSION,
    )
