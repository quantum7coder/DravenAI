import logging
from typing import List, Optional
from uuid import UUID, uuid4
from transformers import AutoTokenizer

from ai_engine.config import config
from ai_engine.schemas.common import PageText
from ai_engine.schemas.search import DocumentChunk

logger = logging.getLogger(__name__)

# Lazy singleton tokenizer for sentence-transformers/all-MiniLM-L6-v2
_tokenizer = None


def get_tokenizer():
    global _tokenizer
    if _tokenizer is None:
        try:
            _tokenizer = AutoTokenizer.from_pretrained(config.EMBEDDING_MODEL_NAME)
        except Exception as e:
            logger.warning(f"Failed to load HuggingFace tokenizer '{config.EMBEDDING_MODEL_NAME}': {e}. Using whitespace fallback.")
            _tokenizer = None
    return _tokenizer


def count_tokens(text: str) -> int:
    tokenizer = get_tokenizer()
    if tokenizer:
        return len(tokenizer.encode(text, add_special_tokens=False))
    return max(1, len(text.split()))


def chunk_document_pages(
    document_id: UUID,
    pages: List[PageText],
    user_id: Optional[UUID] = None,
    original_name: Optional[str] = None,
    extraction_version: str = "1.0",
) -> List[DocumentChunk]:
    """
    Chunks document per page first (never crossing document boundaries).
    Target: 180-220 tokens, 30 token overlap.
    Very short documents -> single chunk.
    Retains page_start, page_end, token_count, chunk_index, document_id.
    """
    chunks: List[DocumentChunk] = []
    chunk_index = 0
    tokenizer = get_tokenizer()

    target_tokens = config.CHUNK_TARGET_TOKENS
    overlap_tokens = config.CHUNK_OVERLAP_TOKENS

    for page_item in pages:
        page_num = page_item.page
        text = page_item.text.strip()
        if not text:
            continue

        if tokenizer is None:
            # Word-based fallback
            words = text.split()
            if len(words) <= target_tokens:
                chunks.append(
                    DocumentChunk(
                        chunk_id=uuid4(),
                        document_id=document_id,
                        user_id=user_id,
                        chunk_index=chunk_index,
                        chunk_text=text,
                        page_start=page_num,
                        page_end=page_num,
                        token_count=len(words),
                        original_name=original_name,
                        extraction_version=extraction_version,
                    )
                )
                chunk_index += 1
                continue

            # Sliding window over words
            start_idx = 0
            step = max(10, target_tokens - overlap_tokens)
            while start_idx < len(words):
                end_idx = min(len(words), start_idx + target_tokens)
                chunk_words = words[start_idx:end_idx]
                chunk_text = " ".join(chunk_words)

                chunks.append(
                    DocumentChunk(
                        chunk_id=uuid4(),
                        document_id=document_id,
                        user_id=user_id,
                        chunk_index=chunk_index,
                        chunk_text=chunk_text,
                        page_start=page_num,
                        page_end=page_num,
                        token_count=len(chunk_words),
                        original_name=original_name,
                        extraction_version=extraction_version,
                    )
                )
                chunk_index += 1

                if end_idx >= len(words):
                    break
                start_idx += step
        else:
            # Tokenizer-based token splitting (disable max length warning by passing truncation=False cleanly)
            tokens = tokenizer.encode(text, add_special_tokens=False, verbose=False)
            if len(tokens) <= target_tokens:
                chunks.append(
                    DocumentChunk(
                        chunk_id=uuid4(),
                        document_id=document_id,
                        user_id=user_id,
                        chunk_index=chunk_index,
                        chunk_text=text,
                        page_start=page_num,
                        page_end=page_num,
                        token_count=len(tokens),
                        original_name=original_name,
                        extraction_version=extraction_version,
                    )
                )
                chunk_index += 1
                continue

            # Sliding window over tokens
            start_idx = 0
            step = max(10, target_tokens - overlap_tokens)
            while start_idx < len(tokens):
                end_idx = min(len(tokens), start_idx + target_tokens)
                slice_tokens = tokens[start_idx:end_idx]
                slice_text = tokenizer.decode(slice_tokens, skip_special_tokens=True).strip()

                chunks.append(
                    DocumentChunk(
                        chunk_id=uuid4(),
                        document_id=document_id,
                        user_id=user_id,
                        chunk_index=chunk_index,
                        chunk_text=slice_text,
                        page_start=page_num,
                        page_end=page_num,
                        token_count=len(slice_tokens),
                        original_name=original_name,
                        extraction_version=extraction_version,
                    )
                )
                chunk_index += 1

                if end_idx >= len(tokens):
                    break
                start_idx += step

    return chunks
