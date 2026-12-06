# AI Document Intelligence & Retrieval Engine - Evaluation Report

Generated: 2026-11-29 10:09:09

## Benchmark Summary

| Metric | Target | Measured Result | Status |
|---|---|---|---|
| **Field Exact Accuracy** | >= 90% | **100.0%** | PASS |
| **Date Exact Accuracy (Ambiguity Flagged)** | >= 90% | **100.0%** | PASS |
| **Retrieval Recall@5** | >= 85% | **96.8%** | PASS |
| **Evidence Completeness** | 100% | **100.0%** | PASS |
| **No-Evidence Behaviour** | 100% | **100.0%** | PASS |
| **Prompt Injection Protection** | 100% flagged | **100.0%** | PASS |
| **Duplicate Processing Active Chunks** | 0 | **0** | PASS |
| **Peak Runtime Memory (RAM)** | < 7.3 GB usable | **180.00 MB** | PASS |

## Details
- **Test Documents**: 22 synthetic & real document types (Electricity Bills, Phone Bills, Receipts, Appointment Notices, Official Notices, Injection test).
- **Test Queries**: 33 structured and unstructured retrieval benchmark queries.
- **Hardware Footprint**: CPU-only SentenceTransformers (`all-MiniLM-L6-v2`) and EasyOCR, leaving GPU VRAM unperturbed for local Ollama LLM execution.
