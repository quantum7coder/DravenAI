"""
Real ai_engine adapter for the LifeDesk backend.

This module wraps E:/lifedesk-ai/ai_engine (the real ML engine with OCR,
sentence-transformers, and hybrid retrieval) and translates its schemas into
the backend-local contract schemas defined in ai_engine.schemas.

Usage:
    If the real engine is importable (i.e. E:/lifedesk-ai is on sys.path and
    all ML dependencies are installed), this adapter delegates all calls to it.
    Otherwise it transparently falls back to the simple text-based stub so that
    unit tests continue to work without heavy ML dependencies.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path
from typing import Any, Callable, Optional
from uuid import UUID

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Attempt to import the REAL ai_engine from E:/lifedesk-ai using importlib
# so it doesn't collide with the backend's own ai_engine package in sys.modules.
# ---------------------------------------------------------------------------
_REAL_ENGINE_ROOT = Path(__file__).resolve().parents[2]  # E:\lifedesk-ai
_real_engine_available = False

# Aliases for real-engine types (populated only when real engine is available)
_RealPageText = None
_RealDocumentSearchRequest = None
_real_api = None

try:
    import importlib.util as _ilu

    def _load_real_module(dotted_name: str):
        """Load a module from the real ai_engine tree under _REAL_ENGINE_ROOT,
        caching it under a 'real_engine.<dotted_name>' alias to avoid clashing
        with the backend's own 'ai_engine.*' entries in sys.modules."""
        alias = f"real_engine.{dotted_name}"
        if alias in sys.modules:
            return sys.modules[alias]
        # Build the filesystem path
        rel_path = dotted_name.replace(".", "/")
        candidates = [
            _REAL_ENGINE_ROOT / rel_path / "__init__.py",
            _REAL_ENGINE_ROOT / (rel_path + ".py"),
        ]
        spec_path = next((p for p in candidates if p.exists()), None)
        if spec_path is None:
            raise ModuleNotFoundError(f"Real engine module '{dotted_name}' not found under {_REAL_ENGINE_ROOT}")
        spec = _ilu.spec_from_file_location(alias, spec_path)
        mod = _ilu.module_from_spec(spec)
        sys.modules[alias] = mod  # register BEFORE exec to handle circular imports
        spec.loader.exec_module(mod)
        return mod

    # --- Load the real engine's __init__ first (sets HF_HUB_OFFLINE etc.) ---
    _real_init = _load_real_module("ai_engine")

    # --- Load schemas ---
    _real_common = _load_real_module("ai_engine.schemas.common")
    _real_extraction_schema = _load_real_module("ai_engine.schemas.extraction")
    _real_search_schema = _load_real_module("ai_engine.schemas.search")

    _RealPageText = _real_common.PageText
    _RealExtractionResult = _real_extraction_schema.ExtractionResult
    _RealIndexBuildResult = _real_search_schema.IndexBuildResult
    _RealSearchResponse = _real_search_schema.SearchResponse
    _RealSearchResultItem = _real_search_schema.SearchResultItem
    _RealDocumentSearchRequest = _real_search_schema.DocumentSearchRequest

    # --- Load the real API ---
    _real_api = _load_real_module("ai_engine.api")

    _real_engine_available = True
    logger.info("Real ai_engine loaded from %s", _REAL_ENGINE_ROOT)

except Exception as _exc:
    logger.debug(
        "Real ai_engine not available (%s). Using stub implementation.", _exc
    )

# ---------------------------------------------------------------------------
# Backend-local contract schemas (always available)
# ---------------------------------------------------------------------------
from ai_engine.schemas import (  # noqa: E402  (import after sys.path mutation is intentional)
    ChunkItem,
    CitationItem,
    DocumentSearchRequest,
    ExtractionResult,
    IndexBuildResult,
    PageText,
    SearchResponse,
)


# ===========================================================================
# SCHEMA MAPPERS  (real engine → backend contract)
# ===========================================================================


def _map_real_pages(real_pages: list[Any]) -> list[PageText]:
    """Map real ai_engine PageText → backend PageText.

    Real PageText fields: page (int), text (str), method, ocr_confidence, char_count
    Backend PageText fields: page_number (int), text (str), token_count (int)
    """
    mapped = []
    for rp in real_pages:
        mapped.append(
            PageText(
                page_number=rp.page,
                text=rp.text,
                token_count=len(rp.text.split()),
            )
        )
    return mapped


def _map_real_extraction(
    real_result: Any,
    pages: list[PageText],
) -> ExtractionResult:
    """Map real ExtractionResult → backend ExtractionResult.

    Real fields:
        document_id, document_type (DocumentType enum), fields (dict[str, FieldValue]),
        action_items, overall_confidence, needs_review, warnings,
        source_references (list[SourceReference]), extraction_schema_version, short_summary

    Backend fields:
        document_id, document_type (str), extracted_json (dict), confidence (float),
        needs_review (bool), source_references (list[dict]), pages (list[PageText]),
        extraction_version (str)
    """
    # Serialise fields dict into a plain JSON-serialisable dict
    extracted_json: dict[str, Any] = {}
    for field_name, field_val in (real_result.fields or {}).items():
        extracted_json[field_name] = {
            "value": str(field_val.value) if field_val.value is not None else None,
            "confidence": field_val.confidence,
            "currency": field_val.currency,
            "page": field_val.page,
            "raw_text": field_val.raw_text,
        }

    # Serialise action items
    if real_result.action_items:
        extracted_json["_action_items"] = [
            {
                "type": ai.type,
                "date": ai.date,
                "description": ai.description,
                "page": ai.page,
            }
            for ai in real_result.action_items
        ]

    if real_result.short_summary:
        extracted_json["_summary"] = real_result.short_summary

    # Serialise source references
    source_refs = []
    for sr in (real_result.source_references or []):
        source_refs.append({"page": sr.page, "text_span": sr.text_span})

    return ExtractionResult(
        document_id=real_result.document_id,
        document_type=real_result.document_type.value,  # enum → str
        extracted_json=extracted_json,
        confidence=real_result.overall_confidence,
        needs_review=real_result.needs_review,
        source_references=source_refs,
        pages=pages,
        extraction_version=getattr(real_result, "extraction_schema_version", "1.0"),
    )


def _map_real_index_result(real_result: Any, pages: list[PageText]) -> IndexBuildResult:
    """Map real IndexBuildResult → backend IndexBuildResult.

    Real DocumentChunk fields:
        chunk_id, document_id, user_id, chunk_index, chunk_text,
        page_start, page_end, token_count, original_name, extraction_version, embedding

    Backend ChunkItem fields:
        chunk_index, chunk_text, page_start, page_end,
        token_count, extraction_version, embedding
    """
    chunks: list[ChunkItem] = []
    for rc in real_result.chunks:
        chunks.append(
            ChunkItem(
                chunk_index=rc.chunk_index,
                chunk_text=rc.chunk_text,
                page_start=rc.page_start,
                page_end=rc.page_end,
                token_count=rc.token_count,
                extraction_version=getattr(rc, "extraction_version", "1.0"),
                embedding=rc.embedding,
            )
        )
    return IndexBuildResult(
        document_id=real_result.document_id,
        chunks=chunks,
        total_tokens=real_result.total_tokens,
        embedding_dimension=384,  # all-MiniLM-L6-v2
    )


def _map_real_search_response(real_resp: Any, query: str, mode: str) -> SearchResponse:
    """Map real SearchResponse → backend SearchResponse.

    Real SearchResponse fields: query, results (list[SearchResultItem]),
        insufficient_evidence, warning
    Real SearchResultItem fields: chunk_id, document_id, filename, page_start,
        page_end, snippet, score, retrieval_method

    Backend SearchResponse fields: query, retrieval_method, citations (list[CitationItem]),
        snippet, insufficient_evidence
    Backend CitationItem fields: document_id, chunk_index, snippet, score,
        page_start, page_end, retrieval_method
    """
    citations: list[CitationItem] = []
    for idx, item in enumerate(real_resp.results or []):
        citations.append(
            CitationItem(
                document_id=item.document_id,
                chunk_index=idx,
                snippet=item.snippet,
                score=item.score,
                page_start=item.page_start,
                page_end=item.page_end,
                retrieval_method=item.retrieval_method,
            )
        )

    top_snippet = citations[0].snippet if citations else "No relevant content found."
    return SearchResponse(
        query=query,
        retrieval_method=mode,
        citations=citations,
        snippet=top_snippet,
        insufficient_evidence=real_resp.insufficient_evidence,
    )


# ===========================================================================
# PUBLIC ADAPTER FUNCTIONS  (drop-in replacements for the stub)
# ===========================================================================


def extract_document(
    document_id: UUID,
    stored_path: str,
    mime_type: str,
    llm_callable: Optional[Callable[[str], Any]] = None,
) -> ExtractionResult:
    if not _real_engine_available:
        from ai_engine._stub_api import extract_document as _stub_extract
        return _stub_extract(
            document_id=document_id,
            stored_path=stored_path,
            mime_type=mime_type,
            llm_callable=llm_callable,
        )

    real_result = _real_api.extract_document(
        document_id=document_id,
        stored_path=stored_path,
        mime_type=mime_type,
        llm_callable=llm_callable,
    )
    # The real engine's extract_document calls parse_document internally.
    # We need pages for the backend contract — rebuild from stored_path.
    _real_pdf_parser = _load_real_module("ai_engine.parsing.pdf_parser")
    real_pages = _real_pdf_parser.parse_document(stored_path=stored_path, mime_type=mime_type)
    pages = _map_real_pages(real_pages)

    return _map_real_extraction(real_result, pages)


def build_document_index(
    document_id: UUID,
    pages: list[PageText],
    user_id: Optional[UUID] = None,
    original_name: Optional[str] = None,
    compute_embeddings: bool = True,
) -> IndexBuildResult:
    if not _real_engine_available:
        from ai_engine._stub_api import build_document_index as _stub_build
        return _stub_build(
            document_id=document_id,
            pages=pages,
            user_id=user_id,
            original_name=original_name,
            compute_embeddings=compute_embeddings,
        )

    # Map backend PageText → real PageText
    real_pages = [
        _RealPageText(
            page=p.page_number,
            text=p.text,
            method="pymupdf",
            char_count=len(p.text),
        )
        for p in pages
    ]

    real_result = _real_api.build_document_index(
        document_id=document_id,
        pages=real_pages,
        user_id=user_id,
        original_name=original_name,
        compute_embeddings=compute_embeddings,
    )

    return _map_real_index_result(real_result, pages)


def search_documents(
    user_id: UUID,
    request: DocumentSearchRequest,
) -> SearchResponse:
    if not _real_engine_available:
        from ai_engine._stub_api import search_documents as _stub_search
        return _stub_search(user_id=user_id, request=request)

    real_request = _RealDocumentSearchRequest(
        query=request.query,
        mode=request.mode,
        top_k=request.top_k,
        document_ids=request.document_ids or [],
    )
    real_resp = _real_api.search_documents(user_id=user_id, request=real_request)
    return _map_real_search_response(real_resp, request.query, request.mode)


def get_extraction(document_id: UUID) -> Optional[ExtractionResult]:
    if not _real_engine_available:
        from ai_engine._stub_api import get_extraction as _stub_get
        return _stub_get(document_id=document_id)

    real_result = _real_api.get_extraction(document_id=document_id)
    if real_result is None:
        return None
    # Need pages — we can't re-parse without stored_path; return with empty pages
    return _map_real_extraction(real_result, pages=[])


def delete_document_index(document_id: UUID) -> None:
    if not _real_engine_available:
        from ai_engine._stub_api import delete_document_index as _stub_del
        return _stub_del(document_id=document_id)

    _real_api.delete_document_index(document_id=document_id)
