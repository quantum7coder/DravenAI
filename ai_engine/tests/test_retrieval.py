import uuid
import pytest
from ai_engine.schemas.search import (
    DocumentSearchRequest,
    SearchResultItem,
)
from ai_engine.retrieval.rrf import reciprocal_rank_fusion
from ai_engine.retrieval.fts import fts_index
from ai_engine.retrieval.faiss_fallback import faiss_store
from ai_engine.retrieval.retriever import search_documents_core, RETRIEVAL_DISCLAIMER
from ai_engine.indexing.embedder import embed_texts


def test_rrf_fusion():
    doc1 = uuid.uuid4()
    doc2 = uuid.uuid4()

    list1 = [
        SearchResultItem(document_id=doc1, page_start=1, page_end=1, snippet="Snippet 1", score=1.0, retrieval_method="keyword"),
        SearchResultItem(document_id=doc2, page_start=1, page_end=1, snippet="Snippet 2", score=0.8, retrieval_method="keyword"),
    ]
    list2 = [
        SearchResultItem(document_id=doc2, page_start=1, page_end=1, snippet="Snippet 2", score=0.95, retrieval_method="semantic"),
        SearchResultItem(document_id=doc1, page_start=1, page_end=1, snippet="Snippet 1", score=0.70, retrieval_method="semantic"),
    ]

    fused = reciprocal_rank_fusion([list1, list2], k=60, top_n=2)
    assert len(fused) == 2
    assert fused[0].retrieval_method == "hybrid"
    # Both items present in both lists get equal combined RRF score
    assert abs(fused[0].score - fused[1].score) < 1e-5


def test_retriever_hybrid_and_evidence():
    user_id = uuid.uuid4()
    doc_id = uuid.uuid4()
    chunk_text = "The refund policy requires cancellation within 14 days of purchase."
    emb = embed_texts([chunk_text])[0]

    # Populate index stores
    chunk_data = {
        "chunk_id": uuid.uuid4(),
        "document_id": doc_id,
        "user_id": user_id,
        "page_start": 1,
        "page_end": 1,
        "chunk_text": chunk_text,
        "snippet": chunk_text,
        "filename": "terms.pdf",
        "embedding": emb,
    }
    fts_index.add_chunks([chunk_data])
    faiss_store.add_chunks([chunk_data])

    req = DocumentSearchRequest(
        query="refund policy cancellation",
        mode="hybrid",
        top_k=3,
    )
    resp = search_documents_core(user_id=user_id, request=req)

    assert resp.insufficient_evidence is False
    assert len(resp.results) > 0
    assert resp.warning == RETRIEVAL_DISCLAIMER
    assert resp.results[0].document_id == doc_id
    assert "refund policy" in resp.results[0].snippet.lower()


def test_no_evidence_behavior():
    user_id = uuid.uuid4()
    req = DocumentSearchRequest(
        query="completely unrelated non-existent query 123xyz987",
        mode="keyword",
        top_k=3,
    )
    resp = search_documents_core(user_id=user_id, request=req)
    assert resp.insufficient_evidence is True
    assert len(resp.results) == 0
