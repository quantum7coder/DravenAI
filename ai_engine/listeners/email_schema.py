from datetime import datetime, timezone
from typing import Any, Dict, Optional, List
from pydantic import BaseModel, Field


class EmailMessage(BaseModel):
    id: str
    thread_id: Optional[str] = None
    sender: str
    recipient: Optional[str] = None
    subject: str
    body: str
    snippet: Optional[str] = None
    received_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    labels: List[str] = Field(default_factory=list)
    category: str = "general"  # bill, appointment, booking, refund, promo, personal
    has_attachments: bool = False
    attachments: List[Dict[str, Any]] = Field(default_factory=list)
    security_warning: Optional[str] = None
    is_read: bool = False
