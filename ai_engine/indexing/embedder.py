import logging
import os
from typing import List
import numpy as np

# Ensure offline mode so SentenceTransformers doesn't attempt to ping HuggingFace Hub
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

from ai_engine.config import config

logger = logging.getLogger(__name__)

# Lazy singleton model for SentenceTransformers
_embedder_model = None


def get_embedder_model():
    """
    Loads sentence-transformers/all-MiniLM-L6-v2 once per process on CPU.
    """
    global _embedder_model
    if _embedder_model is None:
        try:
            from sentence_transformers import SentenceTransformer
            logger.info(f"Loading SentenceTransformer '{config.EMBEDDING_MODEL_NAME}' on {config.EMBEDDING_DEVICE}...")
            _embedder_model = SentenceTransformer(
                config.EMBEDDING_MODEL_NAME,
                device=config.EMBEDDING_DEVICE,
                local_files_only=True,
            )
            _embedder_model.max_seq_length = config.EMBEDDING_MAX_SEQ_LENGTH
        except Exception as e:
            logger.error(f"Failed to load SentenceTransformer: {e}")
            raise RuntimeError(f"Embedding model loading failed: {e}")
    return _embedder_model


def embed_texts(texts: List[str]) -> List[List[float]]:
    """
    Embeds texts with all-MiniLM-L6-v2 on CPU in small batches (4-8) with normalize_embeddings=True.
    Returns 384-dimensional normalized float vectors.
    """
    if not texts:
        return []

    model = get_embedder_model()
    batch_size = config.EMBEDDING_BATCH_SIZE

    embeddings = model.encode(
        texts,
        batch_size=batch_size,
        show_progress_bar=False,
        normalize_embeddings=True,
        convert_to_numpy=True,
    )

    return [emb.tolist() for emb in embeddings]


def embed_query(query: str) -> List[float]:
    """
    Embeds a single search query string.
    """
    model = get_embedder_model()
    emb = model.encode(
        query,
        normalize_embeddings=True,
        convert_to_numpy=True,
    )
    return emb.tolist()
