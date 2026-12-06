from pydantic import BaseModel, Field
from typing import List


class ListenerConfig(BaseModel):
    poll_interval_seconds: int = 60
    skip_promotions: bool = True
    max_emails_per_sync: int = 20
    allowed_categories: List[str] = Field(
        default_factory=lambda: ["bill", "invoice", "appointment", "booking", "refund", "personal"]
    )


listener_config = ListenerConfig()
