import json
import logging
import re
from pathlib import Path
from typing import List, Optional, Dict
from ai_engine.listeners.email_schema import EmailMessage

logger = logging.getLogger(__name__)


def classify_email(sender: str, subject: str, body: str) -> str:
    """Classifies incoming email according to the Email Classification Map:
    - bill / invoice
    - appointment_notice
    - booking_confirmation
    - refund_notification
    - promotional
    - personal
    """
    text = f"{sender} {subject} {body}".lower()

    if any(k in text for k in ["bill", "invoice", "statement", "amount due", "kwh", "due date", "payment due"]):
        return "bill"
    if any(k in text for k in ["appointment", "doctor", "clinic", "dentist", "scheduled with", "reminder: visit"]):
        return "appointment_notice"
    if any(k in text for k in ["booking", "reservation", "confirmed at", "hotel", "pnr", "flight", "ticket"]):
        return "booking_confirmation"
    if any(k in text for k in ["refund", "return received", "credited back", "chargeback"]):
        return "refund_notification"
    if any(k in text for k in ["unsubscribe", "sale", "discount", "offer", "promo", "limited time"]):
        return "promotional"

    return "personal"


class InboxStore:
    """In-memory + disk-persisted inbox storage for user emails."""

    def __init__(self, storage_path: Optional[Path] = None):
        self.storage_path = storage_path or Path(__file__).parent / "inbox_cache.json"
        self._emails: Dict[str, EmailMessage] = {}
        self._has_live_emails = False
        self._load_from_disk()

    def _load_from_disk(self):
        if self.storage_path.exists():
            try:
                data = json.loads(self.storage_path.read_text(encoding="utf-8"))
                for item in data:
                    msg = EmailMessage.model_validate(item)
                    self._emails[msg.id] = msg
                    if not msg.id.startswith("msg_00"):
                        self._has_live_emails = True
                if self._emails:
                    logger.info(f"Loaded {len(self._emails)} emails from {self.storage_path}")
                    return
            except Exception as exc:
                logger.warning(f"Failed to load cached emails from {self.storage_path}: {exc}")

        # Seed sample emails only if cache is completely empty
        self._seed_sample_inbox()

    def _save_to_disk(self):
        try:
            serialized = [e.model_dump(mode="json") for e in self._emails.values()]
            self.storage_path.write_text(json.dumps(serialized, indent=2), encoding="utf-8")
        except Exception as exc:
            logger.warning(f"Failed to save emails to {self.storage_path}: {exc}")

    def _seed_sample_inbox(self):
        """Seed realistic user inbox items so the agent works out of the box."""
        samples = [
            EmailMessage(
                id="msg_001",
                sender="billing@torrentpower.com",
                subject="Torrent Power - Electricity Bill for November 2026",
                body="Dear Customer, your electricity bill of Rs 1250.00 is due on 11 Dec 2026. Account: 8877665501. Units: 170 kWh.",
                category="bill",
            ),
            EmailMessage(
                id="msg_002",
                sender="appointments@cityhealthclinic.org",
                subject="Dental Checkup Appointment Confirmed - Tue 3 Dec",
                body="Your appointment with Dr. Singh is confirmed for Tuesday, 3 December at 10:00 AM at City Dental Clinic.",
                category="appointment_notice",
            ),
            EmailMessage(
                id="msg_003",
                sender="support@zara.com",
                subject="Refund Update: Order #ZR-2026-88123",
                body="We have initiated a refund of INR 3,499 for your returned jacket. It should reflect in your account within 7 business days.",
                category="refund_notification",
            ),
            EmailMessage(
                id="msg_004",
                sender="team@workspace.com",
                subject="Project Strategy sync next Monday",
                body="Hi, can we meet on Monday at 2 PM to go over the Q1 roadmap? Let me know your availability.",
                category="personal",
            ),
        ]
        for s in samples:
            self._emails[s.id] = s

    def add_email(self, email: EmailMessage):
        # If this is a real user email from Gmail, clear the synthetic seed samples
        if not email.id.startswith("msg_00") and not self._has_live_emails:
            # Remove sample emails
            self._emails = {k: v for k, v in self._emails.items() if not k.startswith("msg_00")}
            self._has_live_emails = True

        self._emails[email.id] = email
        self._save_to_disk()

    def list_emails(self, category: Optional[str] = None, limit: int = 10) -> List[EmailMessage]:
        # Return newest first (reversed insertion order)
        emails = list(reversed(list(self._emails.values())))
        if category:
            emails = [e for e in emails if e.category == category]
        return emails[:limit]

    def search_emails(self, query: str) -> List[EmailMessage]:
        """Search emails with relevance ranking so the best matches are first."""
        # Stop words to ignore during query tokenization
        stop_words = {
            "do", "i", "have", "any", "the", "a", "an", "on", "in", "at", "for", "is",
            "to", "my", "me", "recent", "emails", "email", "mail", "inbox", "listed",
            "what", "check", "tell", "from", "with", "about"
        }
        tokens = [t.lower() for t in re.findall(r"\b\w+\b", query) if len(t) > 1 and t.lower() not in stop_words]

        scored: List[tuple[int, EmailMessage]] = []
        for e in reversed(list(self._emails.values())):
            score = 0
            text_subject = e.subject.lower()
            text_body = e.body.lower()
            text_sender = e.sender.lower()

            for t in tokens:
                if t in text_subject:
                    score += 5  # High weight for subject match
                if t in text_sender:
                    score += 4  # Sender match
                if t in text_body:
                    score += 2  # Body match

            # Exact phrase bonus
            if len(tokens) > 1:
                phrase = " ".join(tokens)
                if phrase in text_subject:
                    score += 10
                elif phrase in text_body:
                    score += 6

            if score > 0 or not tokens:
                scored.append((score, e))

        # Sort descending by relevance score
        scored.sort(key=lambda x: x[0], reverse=True)
        return [item[1] for item in scored]

    def get_email(self, email_id: str) -> Optional[EmailMessage]:
        return self._emails.get(email_id)


inbox_store = InboxStore()
