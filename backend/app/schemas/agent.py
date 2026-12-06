from typing import Optional, List, Dict, Any
from uuid import UUID
from pydantic import BaseModel, Field


class AgentChatRequest(BaseModel):
    """Clean single-prompt payload sent from the frontend."""
    prompt: str = Field(..., min_length=1, description="User prompt or question")
    session_id: Optional[str] = Field(default="default", description="Conversation session ID")


class ActionCard(BaseModel):
    action_id: UUID
    type: str  # pay_bill, booking, email, calendar, refund, form
    title: str
    amount: Optional[str] = None
    account: Optional[str] = None
    requires_user_auth: bool = False
    auth_note: Optional[str] = None


class AgentChatResponse(BaseModel):
    """Clean frontend-ready single response format."""
    reply: str
    action: Optional[ActionCard] = None
    source: Optional[str] = None


class ConfirmActionRequest(BaseModel):
    action_id: UUID
    approved: bool = True


class ActionResultResponse(BaseModel):
    action_id: UUID
    success: bool
    message: str
    reference_number: Optional[str] = None
