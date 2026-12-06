import json
import logging
import os
from pathlib import Path
from typing import List, Optional
from uuid import UUID
import numpy as np

from ai_engine.config import config
from ai_engine.schemas.search import SearchResultItem

logger = logging.getLogger(__name__)


class FaissIndexStore:
    """
    Persisted vector index store serving as guaranteed fallback when pgvector is unavailable.
    Uses pure NumPy cosine distance calculation when faiss C-extension DLL is unavailable on Windows Python 3.13.
    """

    def __init__(self, store_dir: Optional[str] = None):
        self.store_dir = Path(store_dir or config.FAISS_INDEX_DIR)
        self.store_dir.mkdir(parents=True, exist_ok=True)
        self.vectors_file = self.store_dir / "vectors.npy"
        self.meta_file = self.store_dir / "metadata.json"

        self.dimension = config.EMBEDDING_DIMENSION
        self.vectors: np.ndarray = np.empty((0, self.dimension), dtype=np.float32)
        self.metadata: List[dict] = []
        self._load()

    def _load(self):
        if self.vectors_file.exists() and self.meta_file.exists():
            try:
                self.vectors = np.load(str(self.vectors_file))
                with open(self.meta_file, "r", encoding="utf-8") as f:
                    self.metadata = json.load(f)
                logger.info(f"Loaded vector store with {len(self.metadata)} vectors.")
                return
            except Exception as e:
                logger.warning(f"Failed to read vector store: {e}. Reinitializing.")

        self.vectors = np.empty((0, self.dimension), dtype=np.float32)
        self.metadata = []

    def _save(self):
        try:
            np.save(str(self.vectors_file), self.vectors)
            with open(self.meta_file, "w", encoding="utf-8") as f:
                json.dump(self.metadata, f)
        except Exception as e:
            logger.error(f"Failed to save vector store: {e}")

    def add_chunks(self, chunks: List[dict]):
        if not chunks:
            return

        new_vecs = []
        new_meta = []
        for c in chunks:
            emb = c.get("embedding")
            if emb:
                v = np.array(emb, dtype=np.float32)
                norm = np.linalg.norm(v)
                if norm > 0:
                    v = v / norm
                new_vecs.append(v)
                new_meta.append({
                    "chunk_id": str(c.get("chunk_id")),
                    "document_id": str(c.get("document_id")),
                    "user_id": str(c.get("user_id")) if c.get("user_id") else None,
                    "page_start": c.get("page_start", 1),
                    "page_end": c.get("page_end", 1),
                    "snippet": c.get("snippet", ""),
                    "filename": c.get("filename"),
                })

        if new_vecs:
            stack_new = np.vstack(new_vecs)
            if len(self.vectors) == 0:
                self.vectors = stack_new
            else:
                self.vectors = np.vstack([self.vectors, stack_new])
            self.metadata.extend(new_meta)
            self._save()

    def delete_document(self, document_id: UUID):
        doc_id_str = str(document_id)
        keep_indices = []
        retained_meta = []

        for idx, m in enumerate(self.metadata):
            if m.get("document_id") != doc_id_str:
                keep_indices.append(idx)
                retained_meta.append(m)

        if len(retained_meta) == len(self.metadata):
            return

        if keep_indices:
            self.vectors = self.vectors[keep_indices]
        else:
            self.vectors = np.empty((0, self.dimension), dtype=np.float32)

        self.metadata = retained_meta
        self._save()

    def search(
        self,
        query_vector: List[float],
        top_k: int = 5,
        user_id: Optional[UUID] = None,
        document_ids: Optional[List[UUID]] = None,
    ) -> List[SearchResultItem]:
        if len(self.vectors) == 0 or len(self.metadata) == 0:
            return []

        q_vec = np.array(query_vector, dtype=np.float32)
        q_norm = np.linalg.norm(q_vec)
        if q_norm > 0:
            q_vec = q_vec / q_norm

        # Compute cosine similarity via dot product on normalized vectors
        scores = np.dot(self.vectors, q_vec)

        # Sort indices descending
        sorted_indices = np.argsort(-scores)

        results: List[SearchResultItem] = []
        target_doc_strs = {str(d) for d in document_ids} if document_ids else None
        target_user_str = str(user_id) if user_id else None

        for idx in sorted_indices:
            if idx >= len(self.metadata):
                continue
            meta = self.metadata[idx]

            # Ownership check (Rule: search respects ownership)
            if target_user_str and meta.get("user_id") and meta.get("user_id") != target_user_str:
                continue

            # Document ID filter
            if target_doc_strs and meta.get("document_id") not in target_doc_strs:
                continue

            score_val = float(scores[idx])
            results.append(
                SearchResultItem(
                    chunk_id=UUID(meta["chunk_id"]) if meta.get("chunk_id") else None,
                    document_id=UUID(meta["document_id"]),
                    filename=meta.get("filename"),
                    page_start=meta.get("page_start", 1),
                    page_end=meta.get("page_end", 1),
                    snippet=meta.get("snippet", ""),
                    score=round(score_val, 4),
                    retrieval_method="semantic",
                )
            )

            if len(results) >= top_k:
                break

        return results


# Global singleton instance
faiss_store = FaissIndexStore()
