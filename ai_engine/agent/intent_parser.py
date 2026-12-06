import re
from typing import Literal

AgentIntent = Literal[
    "greeting",
    "query",
    "read_mail",
    "calendar",
    "pay_bill",
    "chase_refund",
    "book",
    "fill_form",
    "clarify",
]

_GREETING_PATTERNS = re.compile(
    r"^\s*(?:(?:hi|hello|hey|good\s+(?:morning|afternoon|evening)|how\s+are\s+you(?:\s+today)?|thanks|thank\s+you|ok|okay|bye|goodbye|what'?s\s+up)[\s,!?.]*)+$",
    re.IGNORECASE,
)


def classify_user_intent(user_message: str) -> AgentIntent:
    """Classifies user intent deterministically before LLM routing."""
    msg = user_message.strip().lower()

    if _GREETING_PATTERNS.match(msg):
        return "greeting"

    if any(k in msg for k in ["pay bill", "pay my", "pay the bill", "make payment", "bill payment"]):
        return "pay_bill"
    if any(k in msg for k in ["book ", "reservation", "reserve ", "appointment with doctor", "schedule dentist"]):
        return "book"
    if any(k in msg for k in ["calendar", "add event", "schedule meeting", "remind me on", "remind me to"]):
        return "calendar"
    if any(k in msg for k in ["chase refund", "where is my refund", "refund status", "refund follow-up"]):
        return "chase_refund"
    if any(k in msg for k in ["send email", "draft email", "read mail", "read my email", "read my eamil", "check inbox", "summarize thread"]):
        return "read_mail"
    if any(k in msg for k in ["fill form", "fill out", "insurance claim", "submit claim"]):
        return "fill_form"

    return "query"
