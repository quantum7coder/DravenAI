# LifeDesk AI - A3 Personal Chief of Staff
Local-first agentic assistant. FastAPI + PostgreSQL + Ollama + Vue 3.

| Folder | Owner | Scope |
|---|---|---|
| frontend/ | Member 1 | Vue 3 + Vite + TS + Tailwind 4 |
| backend/ | Member 2 | FastAPI, agent, tools, PostgreSQL, scheduler |
| ai_engine/ | Member 3 | OCR, extraction, chunking, embeddings, retrieval, evaluation |
| storage/documents/ | backend | uploaded files (git-ignored) |

Ports: frontend 5173, backend 8000, Ollama 11434, PostgreSQL 5432.
Ownership rule: ai_engine/ never writes business records; it returns validated results to backend/.
