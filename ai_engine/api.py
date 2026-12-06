import logging
from typing import Callable, Dict, List, Optional
from uuid import UUID

from ai_engine.schemas.common import PageText
from ai_engine.schemas.extraction import ExtractionResult
from ai_engine.schemas.search import (
    DocumentSearchRequest,
    SearchResponse,
    IndexBuildResult,
)
from ai_engine.parsing.pdf_parser import parse_document
from ai_engine.classification import classify_document
from ai_engine.extraction.extractor import extract_document_data
from ai_engine.indexing.index_builder import build_document_chunks_and_embeddings
from ai_engine.retrieval.retriever import search_documents_core
from ai_engine.retrieval.fts import fts_index
from ai_engine.retrieval.faiss_fallback import faiss_store
from ai_engine.safety.injection import detect_prompt_injections
from ai_engine.safety.masking import mask_sensitive_snippet

logger = logging.getLogger(__name__)

# Local in-memory cache for extractions (caller persists to document_extractions JSONB)
_EXTRACTIONS_CACHE: Dict[UUID, ExtractionResult] = {}


def extract_document(
    document_id: UUID,
    stored_path: str,
    mime_type: str,
    llm_callable: Optional[Callable[[str], str]] = None,
) -> ExtractionResult:
    """
    Public contract method for document extraction:
    1. Validates intake limits defensively, parses digital or OCR text.
    2. Runs prompt injection detection on document text and flags warnings.
    3. Classifies document via deterministic heuristics + LLM fallback.
    4. Extracts structured fields and validates schema rules.
    5. Caches extraction result in-memory and returns Pydantic ExtractionResult.
    """
    logger.info(f"Extracting document {document_id} from {stored_path}...")
    pages = parse_document(stored_path=stored_path, mime_type=mime_type)

    # Check for adversarial prompt injection in document text
    combined_text = "\n".join(p.text for p in pages)
    injection_warnings = detect_prompt_injections(combined_text)

    # Classification
    doc_type, class_conf = classify_document(pages, llm_callable=llm_callable)

    # Structured extraction
    extraction = extract_document_data(
        document_id=document_id,
        doc_type=doc_type,
        pages=pages,
        llm_callable=llm_callable,
    )

    if injection_warnings:
        extraction.warnings.extend(injection_warnings)
        extraction.needs_review = True

    # Cache extraction
    _EXTRACTIONS_CACHE[document_id] = extraction
    return extraction


def build_document_index(
    document_id: UUID,
    pages: List[PageText],
    user_id: Optional[UUID] = None,
    original_name: Optional[str] = None,
    compute_embeddings: bool = True,
) -> IndexBuildResult:
    """
    Public contract method for chunking and embedding document pages.
    Returns IndexBuildResult (chunks + embeddings); backend persists to PostgreSQL document_chunks.
    Also syncs with local fallback index stores for read-only retrieval.
    """
    logger.info(f"Building document index for {document_id} ({len(pages)} pages)...")
    result = build_document_chunks_and_embeddings(
        document_id=document_id,
        pages=pages,
        user_id=user_id,
        original_name=original_name,
        compute_embeddings=compute_embeddings,
    )

    # Index chunks in local stores for immediate retrieval availability (idempotent: clear previous chunks if re-indexing)
    fts_index.delete_document(document_id)
    faiss_store.delete_document(document_id)

    chunk_dicts = []
    for c in result.chunks:
        masked_text = mask_sensitive_snippet(c.chunk_text)
        chunk_dicts.append({
            "chunk_id": c.chunk_id,
            "document_id": c.document_id,
            "user_id": c.user_id,
            "chunk_index": c.chunk_index,
            "chunk_text": masked_text,
            "snippet": masked_text,
            "page_start": c.page_start,
            "page_end": c.page_end,
            "filename": c.original_name,
            "embedding": c.embedding,
        })

    fts_index.add_chunks(chunk_dicts)
    if compute_embeddings:
        faiss_store.add_chunks(chunk_dicts)

    return result


def search_documents(
    user_id: UUID,
    request: DocumentSearchRequest,
) -> SearchResponse:
    """
    Public contract method for document search. Read-only.
    Backend enforces user ownership by passing authenticated user_id.
    """
    logger.info(f"Executing search for user {user_id}: '{request.query}' (mode={request.mode})...")
    return search_documents_core(user_id=user_id, request=request)


def get_extraction(document_id: UUID) -> Optional[ExtractionResult]:
    """
    Public contract method: returns cached extraction result if present.
    """
    return _EXTRACTIONS_CACHE.get(document_id)


def delete_document_index(document_id: UUID) -> None:
    """
    Public contract method: deletes document index entries from local stores.
    """
    logger.info(f"Deleting document index for {document_id}...")
    fts_index.delete_document(document_id)
    faiss_store.delete_document(document_id)
    _EXTRACTIONS_CACHE.pop(document_id, None)
