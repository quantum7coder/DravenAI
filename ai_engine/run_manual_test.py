"""
Standalone CLI script for manually testing the ai_engine pipeline and LLM extraction
without needing the FastAPI backend or PostgreSQL running.

Usage:
    python ai_engine/run_manual_test.py --file <path_to_pdf_or_image> [--query "<search_query>"] [--use-ollama]
"""

import argparse
import json
import os
import sys
import uuid
from pathlib import Path

# Ensure root directory is on PYTHONPATH
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Set offline flags for cached HuggingFace models
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"

from ai_engine.config import config
from ai_engine.api import (
    extract_document,
    build_document_index,
    search_documents,
    get_extraction,
)
from ai_engine.schemas.search import DocumentSearchRequest
from ai_engine.parsing.pdf_parser import parse_document


def create_ollama_callable(base_url: str = None, model: str = None):
    """
    Creates an Ollama LLM callable to pass into extract_document / classify_document.
    If Ollama is not running, prints a warning and falls back to deterministic extraction.
    """
    import httpx

    url = (base_url or config.OLLAMA_BASE_URL).rstrip("/") + "/api/generate"
    model_name = model or config.OLLAMA_MODEL

    def ollama_generate(prompt: str) -> str:
        try:
            with httpx.Client(timeout=config.OLLAMA_TIMEOUT_SECONDS) as client:
                res = client.post(
                    url,
                    json={
                        "model": model_name,
                        "prompt": prompt,
                        "stream": False,
                        "format": "json",
                        "options": {
                            "num_ctx": config.OLLAMA_NUM_CTX,
                            "temperature": 0.0,
                            "num_predict": 1024,
                        },
                    },
                )
                res.raise_for_status()
                return res.json().get("response", "")
        except Exception as e:
            print(f"\n[Warning] Ollama call to '{url}' failed: {e}")
            print("Falling back to deterministic rule-based extractor.\n")
            return ""

    return ollama_generate


def main():
    parser = argparse.ArgumentParser(description="LifeDesk AI - Manual AI Engine Pipeline Tester")
    parser.add_argument(
        "--file",
        "-f",
        type=str,
        required=True,
        help="Path to the PDF or image file to test.",
    )
    parser.add_argument(
        "--query",
        "-q",
        type=str,
        default=None,
        help="Optional search query to test RAG / hybrid retrieval against the document.",
    )
    parser.add_argument(
        "--use-ollama",
        action="store_true",
        help="Connect to local Ollama service for LLM classification & extraction fallback.",
    )
    parser.add_argument(
        "--ollama-model",
        type=str,
        default=None,
        help=f"Ollama model name (default: {config.OLLAMA_MODEL}).",
    )

    args = parser.parse_args()

    input_path = Path(args.file).resolve()
    if not input_path.exists():
        print(f"[Error] File not found: {input_path}")
        sys.exit(1)

    # Allow arbitrary input directory for manual testing by temporarily updating DOCUMENT_STORAGE_DIR
    config.DOCUMENT_STORAGE_DIR = str(input_path.parent)

    mime_type = "application/pdf"
    if input_path.suffix.lower() in (".jpg", ".jpeg"):
        mime_type = "image/jpeg"
    elif input_path.suffix.lower() == ".png":
        mime_type = "image/png"

    print("=" * 70)
    print(" LIFEDESK AI - MANUAL PIPELINE TEST")
    print("=" * 70)
    print(f"File:      {input_path}")
    print(f"MIME:      {mime_type}")
    print(f"LLM Mode:  {'Ollama (' + (args.ollama_model or config.OLLAMA_MODEL) + ')' if args.use_ollama else 'Deterministic / Heuristics'}")
    print("=" * 70)

    # 1. Setup Ollama callable if requested
    llm_callable = None
    if args.use_ollama:
        llm_callable = create_ollama_callable(model=args.ollama_model)

    doc_id = uuid.uuid4()
    user_id = uuid.uuid4()

    # 2. Extract Document
    print("\n>>> 1. RUNNING PARSING & STRUCTURED EXTRACTION...")
    try:
        extraction = extract_document(
            document_id=doc_id,
            stored_path=str(input_path),
            mime_type=mime_type,
            llm_callable=llm_callable,
        )
    except Exception as e:
        print(f"[Error during extraction]: {e}")
        sys.exit(1)

    print("\n--- EXTRACTION RESULT ---")
    print(f"Document ID:        {extraction.document_id}")
    print(f"Classified Type:    {extraction.document_type.value}")
    print(f"Overall Confidence: {extraction.overall_confidence:.2f}")
    print(f"Needs Review:       {extraction.needs_review}")
    if extraction.warnings:
        print(f"Warnings ({len(extraction.warnings)}):")
        for w in extraction.warnings:
            print(f"  - {w}")

    print("\nExtracted Fields:")
    for fname, fval in extraction.fields.items():
        curr_str = f" {fval.currency}" if fval.currency else ""
        print(f"  * {fname:25}: {str(fval.value) + curr_str:20} (conf: {fval.confidence:.2f}, page: {fval.page})")

    if extraction.action_items:
        print("\nAction Items:")
        for item in extraction.action_items:
            print(f"  * [{item.type}] Date: {item.date} -> {item.description} (page {item.page})")

    if extraction.source_references:
        print("\nSource References (Evidence):")
        for ref in extraction.source_references[:5]:
            print(f"  * [Page {ref.page}] \"{ref.text_span}\"")

    # 3. Build Index (Chunking & Embedding)
    print("\n>>> 2. CHUNKING & EMBEDDING...")
    pages = parse_document(str(input_path), mime_type=mime_type)
    index_res = build_document_index(
        document_id=doc_id,
        pages=pages,
        user_id=user_id,
        original_name=input_path.name,
        compute_embeddings=True,
    )
    print(f"Index built successfully: {index_res.total_chunks} chunks, {index_res.total_tokens} tokens.")

    # 4. Search / Retrieval Test
    test_query = args.query or "due date total amount"
    print(f"\n>>> 3. TESTING HYBRID RETRIEVAL (Query: '{test_query}')...")
    search_req = DocumentSearchRequest(
        query=test_query,
        mode="hybrid",
        top_k=3,
        document_ids=[doc_id],
    )
    search_resp = search_documents(user_id=user_id, request=search_req)

    print(f"Insufficient Evidence: {search_resp.insufficient_evidence}")
    print(f"Search Warning:       {search_resp.warning}")
    print(f"Retrieved Results:    {len(search_resp.results)}")
    for idx, r in enumerate(search_resp.results, start=1):
        print(f"\n  Result #{idx} (Score: {r.score:.4f}, Method: {r.retrieval_method}):")
        print(f"    Page:    {r.page_start} - {r.page_end}")
        print(f"    Snippet: \"{r.snippet.strip()}\"")

    print("\n" + "=" * 70)
    print(" Pipeline test completed successfully.")
    print("=" * 70)


if __name__ == "__main__":
    main()
