import logging
import re
from pathlib import Path
from typing import Dict, List

logger = logging.getLogger(__name__)

DEFAULT_KB_PATH = Path(__file__).resolve().parent.parent / "knowledgebase.md"

_cached_kb: Dict[str, Dict[str, List[str]]] | None = None


def load_knowledgebase(kb_path: Path | None = None, force_reload: bool = False) -> Dict[str, Dict[str, List[str]]]:
    """
    Parses ai_engine/knowledgebase.md into:
    {
        "document_types": { "electricity_bill": ["electricity", ...], ... },
        "fields": { "due_date": ["due date", "payment date", ...], ... }
    }
    """
    global _cached_kb
    if _cached_kb is not None and not force_reload and kb_path is None:
        return _cached_kb

    path = kb_path or DEFAULT_KB_PATH
    kb: Dict[str, Dict[str, List[str]]] = {
        "document_types": {},
        "fields": {},
    }

    if not path.exists():
        logger.warning(f"Knowledgebase file not found at {path}")
        return kb

    current_section: str | None = None
    current_key: str | None = None

    with open(path, "r", encoding="utf-8") as f:
        for raw_line in f:
            line = raw_line.strip()
            if not line or line.startswith("# ") or line.startswith("---"):
                continue

            if line.startswith("## "):
                sec = line[3:].strip().lower()
                if "document" in sec:
                    current_section = "document_types"
                elif "field" in sec:
                    current_section = "fields"
                else:
                    current_section = None
                current_key = None
            elif line.startswith("### ") and current_section:
                current_key = line[4:].strip().lower()
                kb[current_section].setdefault(current_key, [])
            elif line.startswith("- ") and current_section and current_key:
                alias = line[2:].strip()
                if alias:
                    kb[current_section][current_key].append(alias)

    if kb_path is None:
        _cached_kb = kb
    return kb


def get_document_type_keywords() -> Dict[str, List[str]]:
    return load_knowledgebase().get("document_types", {})


def get_field_aliases() -> Dict[str, List[str]]:
    return load_knowledgebase().get("fields", {})
