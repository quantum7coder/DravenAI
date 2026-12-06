from typing import List, Optional
from uuid import UUID

from ai_engine.config import config
from ai_engine.schemas.search import SearchResultItem
from ai_engine.indexing.embedder import embed_query
from ai_engine.retrieval.faiss_fallback import faiss_store


def search_semantic(
    query: str,
    top_k: int = 5,
    user_id: Optional[UUID] = None,
    document_ids: Optional[List[UUID]] = None,
) -> List[SearchResultItem]:
    """
    Executes semantic vector search.
    Uses pgvector if enabled and active; otherwise falls back to persisted FAISS store.
    """
    q_emb = embed_query(query)

    # Use FAISS fallback store (guaranteed baseline per rule 4)
    return faiss_store.search(
        query_vector=q_emb,
        top_k=top_k,
        user_id=user_id,
        document_ids=document_ids,
    )
