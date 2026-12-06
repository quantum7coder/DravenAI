"""
ai_engine package — backend adapter layer.

Import order:
1. schemas  (always available, no ML deps)
2. api      (delegates to adapter → real engine or stub)
"""
from ai_engine.schemas import (
    ChunkItem,
    CitationItem,
    DocumentSearchRequest,
    ExtractionResult,
    IndexBuildResult,
    PageText,
    SearchResponse,
)
from ai_engine.api import (
    build_document_index,
    delete_document_index,
    extract_document,
    get_extraction,
    search_documents,
)

# Export agent module if available from root ai_engine
try:
    from pathlib import Path
    import sys
    _root = Path(__file__).resolve().parents[2]
    if str(_root) not in sys.path:
        sys.path.insert(0, str(_root))
    import ai_engine.agent as agent  # noqa: F401
except Exception:
    pass

__all__ = [
    # schemas
    "ExtractionResult",
    "IndexBuildResult",
    "PageText",
    "ChunkItem",
    "DocumentSearchRequest",
    "CitationItem",
    "SearchResponse",
    # api
    "extract_document",
    "build_document_index",
    "search_documents",
    "get_extraction",
    "delete_document_index",
]
