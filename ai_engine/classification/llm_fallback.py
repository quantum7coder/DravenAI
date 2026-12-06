import json
import logging
from typing import Callable, List, Optional, Tuple
from ai_engine.schemas.common import DocumentType, PageText

logger = logging.getLogger(__name__)

CLASSIFICATION_PROMPT_TEMPLATE = """You are a strict document classifier.
Given the following excerpt of a document, classify it into EXACTLY ONE of the following types:
- electricity_bill
- phone_bill
- receipt
- appointment_notice
- official_notice
- unknown

Document Excerpt:
\"\"\"
{text_excerpt}
\"\"\"

Respond with valid JSON ONLY in this format:
{{"document_type": "<type>", "confidence": <float between 0.0 and 1.0>}}
Do not include any explanation or markdown formatting.
"""


def classify_with_llm(
    pages: List[PageText],
    llm_callable: Optional[Callable[[str], str]] = None,
) -> Tuple[DocumentType, float]:
    """
    Fallback classifier using shared Ollama LLM callable injected by backend.
    Never infers a type if uncertain; falls back to DocumentType.UNKNOWN.
    """
    if not llm_callable:
        logger.warning("No LLM callable provided for classification fallback.")
        return DocumentType.UNKNOWN, 0.0

    # Use first 1500 chars to stay safely within 2K context
    combined_text = "\n".join(p.text for p in pages)[:1500]
    prompt = CLASSIFICATION_PROMPT_TEMPLATE.format(text_excerpt=combined_text)

    try:
        response = llm_callable(prompt)
        # Attempt to parse json
        clean_json = response.strip()
        if clean_json.startswith("```json"):
            clean_json = clean_json[7:]
        if clean_json.startswith("```"):
            clean_json = clean_json[3:]
        if clean_json.endswith("```"):
            clean_json = clean_json[:-3]
        clean_json = clean_json.strip()

        data = json.loads(clean_json)
        dtype_str = data.get("document_type", "unknown").lower()
        confidence = float(data.get("confidence", 0.5))

        for dt in DocumentType:
            if dt.value == dtype_str:
                return dt, round(confidence, 2)
        return DocumentType.UNKNOWN, 0.0
    except Exception as e:
        logger.warning(f"LLM classification fallback failed: {e}")
        return DocumentType.UNKNOWN, 0.0
