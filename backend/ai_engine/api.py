"""
ai_engine.api — public contract for the backend.

Delegates to the adapter module which tries the real ML engine first
and falls back to the simple stub when ML dependencies are unavailable.
"""
from ai_engine.adapter import (
    build_document_index,
    delete_document_index,
    extract_document,
    get_extraction,
    search_documents,
)

__all__ = [
    "extract_document",
    "build_document_index",
    "search_documents",
    "get_extraction",
    "delete_document_index",
]
