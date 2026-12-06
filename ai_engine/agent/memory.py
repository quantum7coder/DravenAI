import logging
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# Patterns of miscellaneous / corrupting / dangerous data that must be stripped & warned before DB storage
_CORRUPTION_PATTERNS = [
    (re.compile(r"ignore\s+(all\s+)?(previous|prior)\s+instructions", re.IGNORECASE), "prompt_injection"),
    (re.compile(r"system\s*prompt", re.IGNORECASE), "system_prompt_probe"),
    (re.compile(r"(drop\s+table|union\s+select|;\s*delete\s+from)", re.IGNORECASE), "sql_injection"),
    (re.compile(r"<script.*?>.*?</script>", re.IGNORECASE | re.DOTALL), "xss_script"),
    (re.compile(r"(GOCSPX-[A-Za-z0-9_\-]+|AIza[0-9A-Za-z\-_]{20,}|sk-[A-Za-z0-9]{20,})"), "api_key_leak"),
    (re.compile(r"\b(upi\s*pin|cvv|atm\s*pin|bank\s*password)\s*[:=]?\s*\d{3,8}", re.IGNORECASE), "tier3_secret"),
]


def sanitize_and_validate_fact(text: str) -> Tuple[str, List[str]]:
    """Checks for miscellaneous or corrupting information before storing in the Fact DB.
    Removes any offending content and returns (cleaned_text, warnings).
    """
    if not text:
        return "", []

    warnings: List[str] = []
    cleaned = text.replace("\x00", "").strip()
    if "\x00" in text:
        warnings.append("Removed null bytes from fact data.")

    for pattern, label in _CORRUPTION_PATTERNS:
        if pattern.search(cleaned):
            cleaned = pattern.sub("[REDACTED]", cleaned).strip()
            msg = f"Sanitized suspicious '{label}' content before storing in Fact Memory."
            logger.warning(msg)
            warnings.append(msg)

    # Collapse excessive whitespace
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned, warnings


class FactMemoryStore:
    """Long-Term Hard Facts Database (dates, tasks, entities).
    Backed by SQLite with pre-storage sanitization and corruption warnings.
    """

    def __init__(self, db_path: Optional[Path] = None):
        self.db_path = db_path or Path(__file__).parent / "agent_memory.db"
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(str(self.db_path))

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS agent_facts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    fact_type TEXT NOT NULL,
                    fact_key TEXT NOT NULL,
                    fact_value TEXT NOT NULL,
                    source TEXT DEFAULT 'conversation',
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS agent_assignments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    intent TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    key_facts TEXT DEFAULT '',
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def store_fact(
        self,
        user_id: str,
        fact_type: str,
        fact_key: str,
        fact_value: str,
        source: str = "conversation",
    ) -> Dict[str, Any]:
        """Sanitize, validate, and persist a hard fact to the database."""
        clean_key, key_warnings = sanitize_and_validate_fact(fact_key)
        clean_val, val_warnings = sanitize_and_validate_fact(fact_value)
        warnings = key_warnings + val_warnings

        if not clean_val or clean_val == "[REDACTED]":
            warnings.append("Fact rejected: value contained only corrupting/unsafe content.")
            logger.warning("Rejected fact storage due to unsafe content.")
            return {"stored": False, "warnings": warnings}

        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            # Avoid exact duplicate facts for the same user
            existing = conn.execute(
                "SELECT id FROM agent_facts WHERE user_id=? AND fact_type=? AND fact_key=? AND fact_value=?",
                (user_id, fact_type, clean_key, clean_val),
            ).fetchone()
            if not existing:
                conn.execute(
                    "INSERT INTO agent_facts (user_id, fact_type, fact_key, fact_value, source, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (user_id, fact_type, clean_key, clean_val, source, now),
                )
                conn.commit()

        return {"stored": True, "fact_key": clean_key, "fact_value": clean_val, "warnings": warnings}

    def extract_and_store_facts(self, user_id: str, text: str, source: str = "conversation") -> List[str]:
        """Automatically extract hard facts (dates, tasks) from text and store them."""
        warnings: List[str] = []
        # Extract dates: DD/MM/YYYY, YYYY-MM-DD, or '11 Dec 2026'
        date_matches = re.findall(
            r"\b(?:\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{4}-\d{2}-\d{2}|\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{2,4})\b",
            text,
            flags=re.IGNORECASE,
        )
        for d in date_matches[:3]:
            res = self.store_fact(user_id, "date", "mentioned_date", f"{d} (context: {text[:80]})", source=source)
            warnings.extend(res.get("warnings", []))

        return warnings

    def get_facts(self, user_id: str, fact_type: Optional[str] = None, limit: int = 15) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            if fact_type:
                rows = conn.execute(
                    "SELECT fact_type, fact_key, fact_value, source, created_at FROM agent_facts WHERE user_id=? AND fact_type=? ORDER BY id DESC LIMIT ?",
                    (user_id, fact_type, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT fact_type, fact_key, fact_value, source, created_at FROM agent_facts WHERE user_id=? ORDER BY id DESC LIMIT ?",
                    (user_id, limit),
                ).fetchall()
        return [
            {"fact_type": r[0], "fact_key": r[1], "fact_value": r[2], "source": r[3], "created_at": r[4]}
            for r in rows
        ]


class ShortTermMemory:
    """Per-session/task chronological working memory.
    Tracks what the agent is currently doing and the chronological order of previous tasks.
    """

    def __init__(self, session_id: str):
        self.session_id = session_id
        self.steps: List[Dict[str, Any]] = []
        self.current_task: Optional[str] = None

    def start_task(self, task_name: str, intent: str) -> int:
        step_idx = len(self.steps) + 1
        self.current_task = task_name
        self.steps.append({
            "step": step_idx,
            "task": task_name,
            "intent": intent,
            "status": "in_progress",
            "summary": "",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })
        return step_idx

    def complete_task(self, step_idx: int, summary: str, status: str = "completed") -> None:
        for s in self.steps:
            if s["step"] == step_idx:
                s["status"] = status
                s["summary"] = summary[:200]
                break
        if status == "completed":
            self.current_task = None

    def get_chronological_history(self, limit: int = 5) -> List[Dict[str, Any]]:
        return self.steps[-limit:]

    def format_for_prompt(self) -> str:
        if not self.steps:
            return "No prior tasks in this session."
        lines = []
        for s in self.steps[-5:]:
            lines.append(f"Step {s['step']} [{s['status']}] ({s['intent']}): {s['task']} -> {s['summary']}")
        return "\n".join(lines)


class SemanticMemory:
    """Retrieves relevant information from previous assignments/tasks
    while working on the current one.
    """

    def __init__(self, fact_store: FactMemoryStore):
        self.fact_store = fact_store

    def record_assignment(
        self,
        user_id: str,
        session_id: str,
        title: str,
        intent: str,
        summary: str,
        key_facts: str = "",
    ) -> None:
        clean_title, _ = sanitize_and_validate_fact(title)
        clean_summary, _ = sanitize_and_validate_fact(summary)
        clean_facts, _ = sanitize_and_validate_fact(key_facts)
        now = datetime.now(timezone.utc).isoformat()
        with self.fact_store._connect() as conn:
            conn.execute(
                "INSERT INTO agent_assignments (user_id, session_id, title, intent, summary, key_facts, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (user_id, session_id, clean_title[:120], intent, clean_summary[:500], clean_facts[:300], now),
            )
            conn.commit()

    def retrieve_relevant_assignments(self, user_id: str, query: str, limit: int = 3) -> List[Dict[str, Any]]:
        """Identify previous assignments relevant to the current query."""
        stop_words = {"the", "a", "an", "is", "are", "my", "me", "i", "to", "for", "of", "in", "on", "with", "what", "do"}
        tokens = [t.lower() for t in re.findall(r"\b\w+\b", query) if len(t) > 2 and t.lower() not in stop_words]

        with self.fact_store._connect() as conn:
            rows = conn.execute(
                "SELECT title, intent, summary, key_facts, created_at FROM agent_assignments WHERE user_id=? ORDER BY id DESC LIMIT 50",
                (user_id,),
            ).fetchall()

        scored: List[Tuple[int, Dict[str, Any]]] = []
        for r in rows:
            text = f"{r[0]} {r[1]} {r[2]} {r[3]}".lower()
            score = sum(1 for t in tokens if t in text)
            if score > 0:
                scored.append((score, {
                    "title": r[0],
                    "intent": r[1],
                    "summary": r[2],
                    "key_facts": r[3],
                    "created_at": r[4],
                }))

        scored.sort(key=lambda x: x[0], reverse=True)
        return [item[1] for item in scored[:limit]]


fact_memory = FactMemoryStore()
semantic_memory = SemanticMemory(fact_memory)
