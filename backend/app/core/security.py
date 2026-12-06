import logging
import os
import re
from typing import Dict, List

logger = logging.getLogger(__name__)

# Patterns of common API keys / tokens that must never appear in logs or responses
_SECRET_PATTERNS = [
    re.compile(r"GOCSPX-[A-Za-z0-9_\-]+"),
    re.compile(r"AIza[0-9A-Za-z\-_]{20,}"),
    re.compile(r"sk-[A-Za-z0-9]{20,}"),
    re.compile(r"Bearer\s+[A-Za-z0-9\-_\.]{15,}", re.IGNORECASE),
]


def redact_secret(value: str | None) -> str:
    """Redact any API key or secret to '*' characters."""
    if not value:
        return ""
    return "*" * min(max(len(value), 8), 16)


def mask_secrets_in_text(text: str, known_secrets: List[str] | None = None) -> str:
    """Replace any known secret values or common API key patterns with '********'."""
    if not text:
        return text
    masked = text
    if known_secrets:
        for secret in known_secrets:
            if secret and len(secret) >= 6 and secret in masked:
                masked = masked.replace(secret, "********")
    for pat in _SECRET_PATTERNS:
        masked = pat.sub("********", masked)
    return masked


class RedactingLogFilter(logging.Filter):
    """Logging filter that ensures API keys and secrets are never exposed in logs."""

    def __init__(self, known_secrets: List[str] | None = None):
        super().__init__()
        self.known_secrets = [s for s in (known_secrets or []) if s and len(s) >= 6]

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = mask_secrets_in_text(record.msg, self.known_secrets)
        if record.args:
            if isinstance(record.args, dict):
                record.args = {
                    k: mask_secrets_in_text(str(v), self.known_secrets) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
            elif isinstance(record.args, tuple):
                record.args = tuple(
                    mask_secrets_in_text(str(a), self.known_secrets) if isinstance(a, str) else a
                    for a in record.args
                )
        return True


def validate_and_redact_api_keys(settings_obj) -> Dict[str, Dict[str, str]]:
    """Validate all configured API keys on startup and return a redacted status summary.
    Never exposes raw key values.
    """
    keys_to_check = {
        "GOOGLE_CLIENT_ID": getattr(settings_obj, "GOOGLE_CLIENT_ID", "") or os.getenv("GOOGLE_CLIENT_ID", ""),
        "GOOGLE_CLIENT_SECRET": getattr(settings_obj, "GOOGLE_CLIENT_SECRET", "") or os.getenv("GOOGLE_CLIENT_SECRET", ""),
        "OPENAI_API_KEY": os.getenv("OPENAI_API_KEY", ""),
        "GEMINI_API_KEY": os.getenv("GEMINI_API_KEY", ""),
    }

    known_secrets: List[str] = []
    report: Dict[str, Dict[str, str]] = {}

    for name, val in keys_to_check.items():
        if not val:
            report[name] = {"status": "not_configured", "value": ""}
            continue

        known_secrets.append(val)
        is_valid = len(val.strip()) >= 8 and not val.strip().startswith("your_")
        report[name] = {
            "status": "valid" if is_valid else "invalid_format",
            "value": redact_secret(val),
        }

    # Attach redacting filter to root logger
    redacting_filter = RedactingLogFilter(known_secrets)
    root_logger = logging.getLogger()
    if not any(isinstance(f, RedactingLogFilter) for f in root_logger.filters):
        root_logger.addFilter(redacting_filter)

    logger.info(f"API Key Validation Summary (redacted): {report}")
    return report
