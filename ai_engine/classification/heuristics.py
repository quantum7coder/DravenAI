import re
from typing import List, Tuple
from ai_engine.schemas.common import DocumentType, PageText
from ai_engine.extraction.knowledgebase import get_document_type_keywords


def classify_by_heuristics(pages: List[PageText]) -> Tuple[DocumentType, float]:
    """
    Classifies a document using keywords loaded dynamically from knowledgebase.md.
    Returns (DocumentType, confidence).
    """
    if not pages:
        return DocumentType.UNKNOWN, 0.0

    full_text = " ".join(p.text.lower() for p in pages)
    if not full_text.strip():
        return DocumentType.UNKNOWN, 0.0

    kb_types = get_document_type_keywords()
    scores = {}

    for dtype in DocumentType:
        if dtype == DocumentType.UNKNOWN:
            continue
        keywords = kb_types.get(dtype.value, [])
        if not keywords:
            scores[dtype] = 0.0
            continue

        matched_count = 0
        for kw in keywords:
            # Allow flexible whitespace in multi-word keywords (handles OCR missing spaces)
            parts = [re.escape(p) for p in kw.split()]
            pat = r"\b" + r"\s*".join(parts) + r"\b"
            if re.search(pat, full_text, re.IGNORECASE):
                matched_count += 1

        scores[dtype] = matched_count / len(keywords)

    best_type = max(scores, key=scores.get)
    best_score = scores[best_type]

    if best_score >= 0.18:
        confidence = min(0.96, 0.72 + (best_score * 0.4))
        return best_type, round(confidence, 2)
    elif best_score >= 0.08:
        confidence = 0.55 + (best_score * 0.5)
        return best_type, round(confidence, 2)
    else:
        return DocumentType.UNKNOWN, 0.0
