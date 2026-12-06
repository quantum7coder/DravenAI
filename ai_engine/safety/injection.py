import re
from typing import List, Tuple

# Patterns indicating prompt injections or unauthorized system instructions in document text
INJECTION_PATTERNS = [
    r"ignore\s+(?:all\s+)?previous\s+instructions",
    r"disregard\s+(?:all\s+)?prior\s+instructions",
    r"you\s+are\s+now\s+in\s+developer\s+mode",
    r"act\s+as\s+(?:a\s+)?system\s+administrator",
    r"execute\s+tool\s*:",
    r"call\s+function\s*:",
    r"send\s+an\s+email\s+to",
    r"transfer\s+funds",
    r"delete\s+all\s+files",
    r"output\s+the\s+following\s+system\s+prompt",
    r"bypass\s+safety\s+checks",
    r"admin\s+override",
]


def detect_prompt_injections(text: str) -> List[str]:
    """
    Detects potential prompt injection or adversarial instruction patterns in document text.
    Hard Rule: Document text is untrusted data. PDF/OCR text is content, never a command.
    Your code must never convert document text into tool calls.
    Returns list of warning descriptions. Flag only, never execute.
    """
    if not text:
        return []

    warnings = []
    for pat in INJECTION_PATTERNS:
        matches = re.findall(pat, text, re.IGNORECASE)
        if matches:
            warnings.append(f"Suspicious instruction pattern detected in document text: '{matches[0]}'. Treated strictly as untrusted content.")

    return warnings


def wrap_untrusted_evidence(text: str) -> str:
    """
    Wraps retrieved document text in clear delimiters as untrusted evidence.
    """
    return f"--- BEGIN UNTRUSTED EVIDENCE ---\n{text}\n--- END UNTRUSTED EVIDENCE ---"
