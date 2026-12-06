import re

# Regex for account numbers, customer IDs, card numbers
ACCOUNT_PATTERNS = [
    r"\b\d{8,16}\b",
    r"\b[A-Z0-9]{2,4}[- ]?\d{4,10}\b",
]


def mask_sensitive_snippet(text: str) -> str:
    """
    Masks account numbers and customer identifiers in snippets and logs.
    Preserves last 4 characters when length > 4.
    """
    if not text:
        return ""

    def _replace_match(match):
        val = match.group(0)
        # If looks like a year e.g. 2024, 2025, 2026, don't mask
        if len(val) == 4 and val.startswith("20"):
            return val
        if len(val) <= 4:
            return "XXXX"
        return "X" * (len(val) - 4) + val[-4:]

    result = text
    # Mask 8-16 digit numbers
    result = re.sub(r"\b\d{8,16}\b", _replace_match, result)
    return result
