from typing import List, Optional, Literal
from uuid import UUID
from pydantic import BaseModel, Field


class DocumentSearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=1000)
    mode: Literal["keyword", "semantic", "hybrid"] = "hybrid"
    top_k: int = Field(default=5, ge=1, le=10)
    document_ids: Optional[List[UUID]] = Field(default_factory=list)


class SearchResultItem(BaseModel):
    chunk_id: Optional[UUID] = None
    document_id: UUID
    filename: Optional[str] = None
    page_start: int
    page_end: int
    snippet: str
    score: float
    retrieval_method: Literal["keyword", "semantic", "hybrid"]


class SearchResponse(BaseModel):
    query: str
    results: List[SearchResultItem] = Field(default_factory=list)
    insufficient_evidence: bool = False
    warning: Optional[str] = None


class DocumentChunk(BaseModel):
    chunk_id: Optional[UUID] = None
    document_id: UUID
    user_id: Optional[UUID] = None
    chunk_index: int
    chunk_text: str
    page_start: int
    page_end: int
    token_count: int
    original_name: Optional[str] = None
    extraction_version: str = "1.0"
    embedding: Optional[List[float]] = None


class IndexBuildResult(BaseModel):
    document_id: UUID
    chunks: List[DocumentChunk]
    total_chunks: int
    total_tokens: int
    extraction_version: str = "1.0"
