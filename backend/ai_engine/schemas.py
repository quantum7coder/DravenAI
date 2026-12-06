from typing import Any, Literal
from uuid import UUID, uuid4
from pydantic import BaseModel, Field


class PageText(BaseModel):
    page_number: int
    text: str
    token_count: int = 0


class ExtractionResult(BaseModel):
    document_id: UUID
    document_type: str = "general"
    extracted_json: dict[str, Any] = Field(default_factory=dict)
    confidence: float = 1.0
    needs_review: bool = False
    source_references: list[dict[str, Any]] | dict[str, Any] = Field(default_factory=list)
    pages: list[PageText] = Field(default_factory=list)
    extraction_version: str = "1.0.0"


class ChunkItem(BaseModel):
    chunk_index: int
    chunk_text: str
    page_start: int
    page_end: int
    token_count: int
    extraction_version: str = "1.0.0"
    embedding: list[float] | None = None


class IndexBuildResult(BaseModel):
    document_id: UUID
    chunks: list[ChunkItem] = Field(default_factory=list)
    total_tokens: int = 0
    embedding_dimension: int | None = 384


class DocumentSearchRequest(BaseModel):
    query: str
    mode: Literal["hybrid", "keyword", "semantic"] = "hybrid"
    top_k: int = 5
    document_ids: list[UUID] | None = None


class CitationItem(BaseModel):
    document_id: UUID
    chunk_index: int
    snippet: str
    score: float = 1.0
    page_start: int = 1
    page_end: int = 1
    retrieval_method: str = "hybrid"


class SearchResponse(BaseModel):
    query: str
    retrieval_method: str = "hybrid"
    citations: list[CitationItem] = Field(default_factory=list)
    snippet: str = ""
    insufficient_evidence: bool = False
