from typing import Literal
import uuid
from pydantic import BaseModel, Field


class SearchDocumentsRequest(BaseModel):
    query: str = Field(..., min_length=1, description="Search query string")
    mode: Literal["hybrid", "keyword", "semantic"] = Field(
        default="hybrid",
        description="Search retrieval mode",
    )
    top_k: int = Field(default=5, ge=1, le=50, description="Max citations to return")
    document_ids: list[uuid.UUID] | None = Field(
        default=None,
        description="Optional filter by document IDs",
    )


class CitationResponse(BaseModel):
    document_id: uuid.UUID
    chunk_index: int
    snippet: str
    score: float
    page_start: int
    page_end: int
    retrieval_method: str


class SearchDocumentsResponse(BaseModel):
    query: str
    retrieval_method: str
    citations: list[CitationResponse] = Field(default_factory=list)
    snippet: str
    insufficient_evidence: bool = False
