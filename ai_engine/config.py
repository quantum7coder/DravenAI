import os
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class AIEngineConfig(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

    # Document intake limits
    DOCUMENT_STORAGE_DIR: str = os.getenv("DOCUMENT_STORAGE_DIR", "../storage/documents")
    MAX_UPLOAD_MB: int = int(os.getenv("MAX_UPLOAD_MB", 15))
    MAX_PDF_PAGES: int = int(os.getenv("MAX_PDF_PAGES", 30))
    MIN_PAGE_CHARS_FOR_OCR: int = int(os.getenv("MIN_PAGE_CHARS_FOR_OCR", 30))
    OCR_RENDER_DPI: int = int(os.getenv("OCR_RENDER_DPI", 250))

    # Ollama LLM settings (reused via backend injection / config)
    OLLAMA_BASE_URL: str = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
    OLLAMA_MODEL: str = os.getenv("OLLAMA_MODEL", "qwen3.5:2b-q4_K_M")
    OLLAMA_NUM_CTX: int = int(os.getenv("OLLAMA_NUM_CTX", 2048))
    OLLAMA_TIMEOUT_SECONDS: int = int(os.getenv("OLLAMA_TIMEOUT_SECONDS", 120))

    # Extraction confidence thresholds
    CONFIDENCE_THRESHOLD_REVIEW: float = float(os.getenv("CONFIDENCE_THRESHOLD_REVIEW", 0.80))
    HEURISTIC_CONFIDENCE_THRESHOLD: float = float(os.getenv("HEURISTIC_CONFIDENCE_THRESHOLD", 0.70))

    # Embedding settings
    EMBEDDING_MODEL_NAME: str = os.getenv("EMBEDDING_MODEL_NAME", "sentence-transformers/all-MiniLM-L6-v2")
    EMBEDDING_DEVICE: str = os.getenv("EMBEDDING_DEVICE", "cpu")
    EMBEDDING_BATCH_SIZE: int = int(os.getenv("EMBEDDING_BATCH_SIZE", 4))
    EMBEDDING_MAX_SEQ_LENGTH: int = int(os.getenv("EMBEDDING_MAX_SEQ_LENGTH", 256))
    EMBEDDING_DIMENSION: int = 384

    # Chunking settings (180-220 tokens, 30 token overlap)
    CHUNK_TARGET_TOKENS: int = int(os.getenv("CHUNK_TARGET_TOKENS", 200))
    CHUNK_OVERLAP_TOKENS: int = int(os.getenv("CHUNK_OVERLAP_TOKENS", 30))

    # Retrieval settings
    ENABLE_PGVECTOR: bool = os.getenv("ENABLE_PGVECTOR", "false").lower() in ("true", "1", "yes")
    FAISS_INDEX_DIR: str = os.getenv("FAISS_INDEX_DIR", "ai_engine/faiss_store")
    RRF_K: int = int(os.getenv("RRF_K", 60))
    MAX_RETRIEVED_TOKENS: int = int(os.getenv("MAX_RETRIEVED_TOKENS", 700))
    INSUFFICIENT_EVIDENCE_SCORE_THRESHOLD: float = float(os.getenv("INSUFFICIENT_EVIDENCE_SCORE_THRESHOLD", 0.015))

    # Schema version
    EXTRACTION_SCHEMA_VERSION: str = "1.0"


config = AIEngineConfig()
