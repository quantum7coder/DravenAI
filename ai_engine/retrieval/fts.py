import logging
import re
from typing import List, Optional
from uuid import UUID

from ai_engine.schemas.search import SearchResultItem

logger = logging.getLogger(__name__)


class MockFtsIndex:
    """
    In-memory mock for FTS when querying without an active PostgreSQL connection during local testing / offline operation.
    When PostgreSQL is connected, the backend runs queries on document_chunks.search_vector using simple GIN.
    """

    def __init__(self):
        self.documents: List[dict] = []

    def add_chunks(self, chunks: List[dict]):
        self.documents.extend(chunks)

    def delete_document(self, document_id: UUID):
        self.documents = [d for d in self.documents if str(d.get("document_id")) != str(document_id)]

    def search(
        self,
        query: str,
        top_k: int = 5,
        user_id: Optional[UUID] = None,
        document_ids: Optional[List[UUID]] = None,
    ) -> List[SearchResultItem]:
        tokens = [t.lower() for t in re.findall(r"\w+", query) if len(t) > 2]
        if not tokens:
            return []

        scored_items = []
        target_doc_strs = {str(d) for d in document_ids} if document_ids else None
        target_user_str = str(user_id) if user_id else None

        for d in self.documents:
            if target_user_str and d.get("user_id") and str(d.get("user_id")) != target_user_str:
                continue
            if target_doc_strs and str(d.get("document_id")) not in target_doc_strs:
                continue

            text_lower = d.get("chunk_text", "").lower()
            matches = sum(1 for t in tokens if t in text_lower)
            if matches > 0:
                score = matches / len(tokens)
                scored_items.append((score, d))

        scored_items.sort(key=lambda x: x[0], reverse=True)

        results = []
        for score, d in scored_items[:top_k]:
            results.append(
                SearchResultItem(
                    chunk_id=d.get("chunk_id"),
                    document_id=d.get("document_id"),
                    filename=d.get("filename"),
                    page_start=d.get("page_start", 1),
                    page_end=d.get("page_end", 1),
                    snippet=d.get("chunk_text", "")[:300],
                    score=round(score, 4),
                    retrieval_method="keyword",
                )
            )
        return results


fts_index = MockFtsIndex()


def search_keyword(
    query: str,
    top_k: int = 5,
    user_id: Optional[UUID] = None,
    document_ids: Optional[List[UUID]] = None,
) -> List[SearchResultItem]:
    """
    Executes keyword FTS search.
    """
    return fts_index.search(
        query=query,
        top_k=top_k,
        user_id=user_id,
        document_ids=document_ids,
    )
