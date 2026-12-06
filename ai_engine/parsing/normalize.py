import re
import unicodedata


def normalize_whitespace(text: str) -> str:
    """
    Normalizes unicode, converts carriage returns and tabs, strips trailing whitespace,
    and collapses multiple blank lines into at most two newlines.
    """
    if not text:
        return ""

    # Normalize unicode to NFKC
    text = unicodedata.normalize("NFKC", text)

    # Standardize line endings
    text = text.replace("\r\n", "\n").replace("\r", "\n")

    # Replace unusual unicode whitespace with regular space
    text = re.sub(r"[\t\f\v\u00a0\u2000-\u200b\u202f\u205f\u3000]", " ", text)

    # Clean multiple spaces per line
    lines = []
    for line in text.split("\n"):
        cleaned = re.sub(r"[ ]{2,}", " ", line.strip())
        lines.append(cleaned)

    # Join and eliminate excessive blank lines (max 2 consecutive newlines)
    result = "\n".join(lines)
    result = re.sub(r"\n{3,}", "\n\n", result)
    return result.strip()
