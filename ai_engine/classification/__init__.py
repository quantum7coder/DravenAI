from typing import Callable, List, Optional, Tuple
from ai_engine.config import config
from ai_engine.schemas.common import DocumentType, PageText
from ai_engine.classification.heuristics import classify_by_heuristics
from ai_engine.classification.llm_fallback import classify_with_llm


def classify_document(
    pages: List[PageText],
    llm_callable: Optional[Callable[[str], str]] = None,
) -> Tuple[DocumentType, float]:
    """
    Classifies document pages:
    1. Runs deterministic heuristics first.
    2. If heuristics confidence < HEURISTIC_CONFIDENCE_THRESHOLD, calls LLM fallback if provided.
    3. Unknown -> returns (DocumentType.UNKNOWN, confidence).
    """
    doc_type, confidence = classify_by_heuristics(pages)
    if confidence >= config.HEURISTIC_CONFIDENCE_THRESHOLD and doc_type != DocumentType.UNKNOWN:
        return doc_type, confidence

    # Run LLM fallback if available
    if llm_callable is not None:
        llm_type, llm_conf = classify_with_llm(pages, llm_callable)
        if llm_type != DocumentType.UNKNOWN:
            return llm_type, llm_conf

    return doc_type, confidence
