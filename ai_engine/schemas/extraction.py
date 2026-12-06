from decimal import Decimal
from typing import Any, Dict, List, Optional, Union
from uuid import UUID
from pydantic import BaseModel, Field
from ai_engine.schemas.common import DocumentType


class SourceReference(BaseModel):
    page: int = Field(..., ge=1, description="Page number where evidence was found")
    text_span: str = Field(..., description="Exact or near-exact quote from source text as evidence")


class FieldValue(BaseModel):
    value: Optional[Union[str, Decimal, int, float, bool, Dict[str, Any]]] = None
    currency: Optional[str] = None
    confidence: float = Field(..., ge=0.0, le=1.0)
    page: int = Field(..., ge=1)
    raw_text: Optional[str] = None


class ActionItem(BaseModel):
    type: str = Field(..., description="e.g. payment_deadline, response_deadline, appointment")
    date: Optional[str] = Field(None, description="ISO format date YYYY-MM-DD or datetime if available")
    description: str
    page: int = Field(..., ge=1)


class ExtractionResult(BaseModel):
    document_id: UUID
    document_type: DocumentType
    fields: Dict[str, FieldValue] = Field(default_factory=dict)
    action_items: List[ActionItem] = Field(default_factory=list)
    overall_confidence: float = Field(..., ge=0.0, le=1.0)
    needs_review: bool = False
    warnings: List[str] = Field(default_factory=list)
    source_references: List[SourceReference] = Field(default_factory=list)
    extraction_schema_version: str = "1.0"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    short_summary: Optional[str] = None
