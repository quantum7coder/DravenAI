from datetime import datetime
from typing import Any
import uuid
from pydantic import BaseModel, ConfigDict

from app.models.document import DocumentStatus


class DocumentBase(BaseModel):
    filename: str
    mime_type: str
    file_size: int


class DocumentUploadResponse(DocumentBase):
    id: uuid.UUID
    user_id: uuid.UUID
    status: DocumentStatus
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class DocumentStatusResponse(BaseModel):
    id: uuid.UUID
    status: DocumentStatus
    error_message: str | None = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class DocumentExtractionResponse(BaseModel):
    id: uuid.UUID
    document_id: uuid.UUID
    document_type: str
    extracted_json: dict[str, Any]
    overall_confidence: float
    needs_review: bool
    source_references: list[Any] | dict[str, Any]
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
