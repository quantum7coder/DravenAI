from pydantic import BaseModel, Field
from typing import Optional, Dict, Any
from uuid import UUID, uuid4


class ActionPlan(BaseModel):
    action_id: UUID = Field(default_factory=uuid4)
    tool_name: str
    task_number: int  # 1-6
    summary: str  # One-line human description shown in chat
    details: Dict[str, Any]  # Key-value pairs shown in the confirmation card
    credential_tier_needed: int = 1  # 1, 2, or 3
    is_reversible: bool = False
    estimated_duration: str = "< 30 seconds"
    requires_auth_gate: bool = False
    auth_gate_message: Optional[str] = None
    status: str = "pending"  # pending, confirmed, cancelled, executed, failed


class ActionResult(BaseModel):
    action_id: UUID
    success: bool
    message: str  # Human-readable outcome
    reference_number: Optional[str] = None
    follow_up_suggested: Optional[str] = None
    details: Optional[Dict[str, Any]] = None
