import uuid
from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ai_engine.api import search_documents
from ai_engine.schemas import DocumentSearchRequest
from app.api.deps import get_current_user_id, get_db
from app.models.chunk import DocumentChunk
from app.schemas.search import (
    CitationResponse,
    SearchDocumentsRequest,
    SearchDocumentsResponse,
)

router = APIRouter(prefix="/search", tags=["search"])


@router.post(
    "/documents",
    response_model=SearchDocumentsResponse,
    status_code=status.HTTP_200_OK,
    summary="Search document knowledge base",
)
async def search_documents_endpoint(
    payload: SearchDocumentsRequest,
    user_id: uuid.UUID = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
) -> SearchDocumentsResponse:
    """Authenticates the user and queries document chunks from the database
    with fallback to ai_engine in-memory registry.
    Returns citations with snippet previews, scores, and evidence flags.
    """
    # 1. Query persisted chunks from PostgreSQL / database for this user
    stmt = select(DocumentChunk).where(DocumentChunk.user_id == user_id)
    if payload.document_ids:
        stmt = stmt.where(DocumentChunk.document_id.in_(payload.document_ids))

    res = await db.execute(stmt)
    db_chunks = res.scalars().all()

    query_terms = [t.lower() for t in payload.query.split()]
    citations: list[CitationResponse] = []

    for chunk in db_chunks:
        text_lower = chunk.chunk_text.lower()
        match_score = sum(1.0 for term in query_terms if term in text_lower)
        if match_score > 0 or payload.mode == "semantic":
            score = round((match_score / max(1, len(query_terms))) * 0.9 + 0.1, 4)
            snippet = chunk.chunk_text[:200] + ("..." if len(chunk.chunk_text) > 200 else "")
            citations.append(
                CitationResponse(
                    document_id=chunk.document_id,
                    chunk_index=chunk.chunk_index,
                    snippet=snippet,
                    score=score,
                    page_start=chunk.page_start,
                    page_end=chunk.page_end,
                    retrieval_method=payload.mode,
                )
            )

    # 2. If database yielded results, sort and return
    if citations:
        citations.sort(key=lambda c: c.score, reverse=True)
        top_citations = citations[: payload.top_k]
        return SearchDocumentsResponse(
            query=payload.query,
            retrieval_method=payload.mode,
            citations=top_citations,
            snippet=top_citations[0].snippet,
            insufficient_evidence=False,
        )

    # 3. Fallback to ai_engine stateless / in-memory index
    engine_request = DocumentSearchRequest(
        query=payload.query,
        mode=payload.mode,
        top_k=payload.top_k,
        document_ids=payload.document_ids,
    )
    engine_response = search_documents(user_id=user_id, request=engine_request)

    fallback_citations = [
        CitationResponse(
            document_id=c.document_id,
            chunk_index=c.chunk_index,
            snippet=c.snippet,
            score=c.score,
            page_start=c.page_start,
            page_end=c.page_end,
            retrieval_method=c.retrieval_method,
        )
        for c in engine_response.citations
    ]

    return SearchDocumentsResponse(
        query=engine_response.query,
        retrieval_method=engine_response.retrieval_method,
        citations=fallback_citations,
        snippet=engine_response.snippet,
        insufficient_evidence=engine_response.insufficient_evidence,
    )
