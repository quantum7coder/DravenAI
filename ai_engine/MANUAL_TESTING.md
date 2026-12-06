# LifeDesk AI - Document Intelligence & Manual Testing Guide

This guide explains how to manually test the entire Document Intelligence, OCR, Extraction, and Search/RAG pipeline **without starting the PostgreSQL database or the FastAPI backend**.

---

## 1. Prerequisites

Activate your project virtual environment:

### Windows (PowerShell):
```powershell
.\env\Scripts\Activate.ps1
```

*(Optional)* If you want to test LLM fallback and structured extraction using local Ollama:
Make sure your Ollama instance is running:
```powershell
ollama run qwen3.5:2b-q4_K_M
```

---

## 2. Running the Manual Testing CLI

We provide a dedicated CLI tool: `ai_engine/run_manual_test.py`.

### A. Basic Test (Deterministic Heuristics + Rule-based Extractor)
Runs PDF text extraction (PyMuPDF / EasyOCR), deterministic heuristics classification, regex field extraction, chunking, 384-dim CPU embedding, and hybrid search:

```powershell
python ai_engine/run_manual_test.py --file "ai_engine/eval/dataset/digital/elec_bill_1.pdf"
```

### B. Test with a Custom Search Query (RAG Evidence Retrieval)
Ask any question to test whether hybrid retrieval finds the exact snippet and citation:

```powershell
python ai_engine/run_manual_test.py --file "ai_engine/eval/dataset/digital/elec_bill_1.pdf" --query "when is the bill due"
```

### C. Test with Local Ollama LLM
Enables LLM classification fallback and schema-constrained JSON extraction:

```powershell
python ai_engine/run_manual_test.py --file "ai_engine/eval/dataset/digital/elec_bill_1.pdf" --use-ollama --ollama-model qwen3.5:2b-q4_K_M
```

### D. Testing an Image (JPEG / PNG)
EasyOCR automatically processes image files on the CPU:

```powershell
python ai_engine/run_manual_test.py --file "path/to/receipt.jpg" --query "what was the grand total"
```

---

## 3. Testing Directly from Python / Interactive REPL

You can also test directly in a Python shell:

```python
import uuid
from ai_engine.api import extract_document, build_document_index, search_documents
from ai_engine.schemas.search import DocumentSearchRequest
from ai_engine.parsing.pdf_parser import parse_document

doc_id = uuid.uuid4()
user_id = uuid.uuid4()
file_path = "ai_engine/eval/dataset/digital/elec_bill_1.pdf"

# 1. Extract fields
result = extract_document(
    document_id=doc_id,
    stored_path=file_path,
    mime_type="application/pdf"
)
print("Document Type:", result.document_type)
print("Amount:", result.fields.get("amount"))
print("Due Date:", result.fields.get("due_date"))

# 2. Build Search Index (Chunks + CPU Embeddings)
pages = parse_document(file_path, "application/pdf")
index = build_document_index(doc_id, pages, user_id=user_id, compute_embeddings=True)
print("Total Chunks:", index.total_chunks)

# 3. Hybrid Search
search_res = search_documents(
    user_id=user_id,
    request=DocumentSearchRequest(query="due date total amount", mode="hybrid")
)
for r in search_res.results:
    print(f"[Score: {r.score}] Page {r.page_start}: {r.snippet[:100]}")
```

---

## 4. Running the Full Automated Benchmark

To run all unit tests or the complete evaluation suite across the 21 test documents and 32 queries:

```powershell
# Run all unit tests
pytest ai_engine/tests/

# Run the 21-document benchmark and generate eval report
python -m ai_engine.evaluation.run_eval
```
