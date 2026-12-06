from enum import Enum
from typing import Optional, Literal
from pydantic import BaseModel, Field


class DocumentType(str, Enum):
    ELECTRICITY_BILL = "electricity_bill"
    PHONE_BILL = "phone_bill"
    RECEIPT = "receipt"
    APPOINTMENT_NOTICE = "appointment_notice"
    OFFICIAL_NOTICE = "official_notice"
    UNKNOWN = "unknown"


class PageText(BaseModel):
    page: int = Field(..., ge=1, description="1-based page number")
    text: str = Field(..., description="Extracted plain text of page")
    method: Literal["pymupdf", "ocr"] = Field(..., description="Method used for extraction")
    ocr_confidence: Optional[float] = Field(None, ge=0.0, le=1.0, description="Average OCR confidence if OCR was used")
    char_count: int = Field(0, description="Number of characters in the normalized text")

    def __init__(self, **data):
        super().__init__(**data)
        if not self.char_count:
            self.char_count = len(self.text)
