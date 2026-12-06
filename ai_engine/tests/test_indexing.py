import uuid
import pytest
from ai_engine.schemas.common import PageText
from ai_engine.indexing.chunker import chunk_document_pages, count_tokens
from ai_engine.indexing.embedder import embed_texts, embed_query
from ai_engine.indexing.index_builder import build_document_chunks_and_embeddings


def test_chunker_basic():
    doc_id = uuid.uuid4()
    pages = [
        PageText(
            page=1,
            text="This is page one text with standard utility information.",
            method="pymupdf",
        ),
        PageText(
            page=2,
            text="This is page two text detailing terms and conditions.",
            method="pymupdf",
        ),
    ]

    chunks = chunk_document_pages(document_id=doc_id, pages=pages)
    assert len(chunks) == 2
    assert chunks[0].page_start == 1
    assert chunks[0].page_end == 1
    assert chunks[1].page_start == 2
    assert chunks[1].page_end == 2
    assert chunks[0].document_id == doc_id
    assert chunks[1].document_id == doc_id


def test_chunker_never_crosses_documents():
    doc_id_1 = uuid.uuid4()
    doc_id_2 = uuid.uuid4()
    pages_1 = [PageText(page=1, text="Document 1 text", method="pymupdf")]
    pages_2 = [PageText(page=1, text="Document 2 text", method="pymupdf")]

    c1 = chunk_document_pages(doc_id_1, pages_1)
    c2 = chunk_document_pages(doc_id_2, pages_2)

    assert all(c.document_id == doc_id_1 for c in c1)
    assert all(c.document_id == doc_id_2 for c in c2)


def test_embedding_output():
    texts = ["Electricity bill for consumer 123456", "Payment due date is 15 Dec 2026"]
    embeddings = embed_texts(texts)
    assert len(embeddings) == 2
    assert len(embeddings[0]) == 384
    assert len(embeddings[1]) == 384

    q_emb = embed_query("when is the bill due?")
    assert len(q_emb) == 384


def test_index_builder():
    doc_id = uuid.uuid4()
    pages = [
        PageText(
            page=1,
            text="Payment due date is 15 Dec 2026. Total Amount: Rs 1450.00",
            method="pymupdf",
        )
    ]
    result = build_document_chunks_and_embeddings(
        document_id=doc_id,
        pages=pages,
        compute_embeddings=True,
    )
    assert result.document_id == doc_id
    assert result.total_chunks == 1
    assert result.chunks[0].embedding is not None
    assert len(result.chunks[0].embedding) == 384
