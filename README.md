# LifeDesk AI — Personal Chief-of-Staff Agent

LifeDesk AI is a **local-first, privacy-focused personal chief-of-staff AI assistant** built for the **Homingo Hackathon**. It combines a conversational web UI, a FastAPI backend, an AI orchestration layer with 3-tier memory, local LLM inference via Ollama (`qwen2.5:1.5b`), document RAG, and live read-only Gmail integration with in-memory OCR scanning for scanned PDF attachments.

> **"Trusted with real tasks. Careful with money. Careful with private data."**

---

## Key Capabilities

- **Single-Prompt Conversational Agent (`POST /api/v1/agent/chat`)**: Handles casual conversation, live Gmail queries, document Q&A, and action proposals from one unified prompt.
- **Live Gmail Integration (Read-Only OAuth 2.0)**:
  - Connects securely via Google OAuth 2.0 (`gmail.readonly`) with encrypted refresh-token persistence (`CredentialVault`) and automatic token refresh.
  - Supports targeted inbox filtering: **recent**, **urgent**, **important**, **unread**, **today**, and **by sender** (`from:<name>`).
- **In-Memory PDF & OCR Scanning**:
  - Automatically detects PDF attachments in emails, verifies email legitimacy (phishing/spoofing/extension guardrails), and scans even image-only/scanned PDFs in memory using **PyMuPDF + RapidOCR** without saving sensitive files unnecessarily.
- **3-Tier AI Agent Memory**:
  - **Short-Term Memory**: Session-scoped chronological task & PDF context (prevents cross-session or cross-sender data leakage).
  - **Hard Facts Memory (`agent_memory.db`)**: SQLite-backed long-term fact storage with pre-storage sanitization against prompt injection, SQLi, XSS, and secret leaks.
  - **Semantic Memory**: Retrieves relevant previous assignments when needed without overriding new instructions.
- **Safety & Security Guardrails**:
  - **Propose-Then-Confirm (R1)**: External actions (bills, calendar, bookings, refunds, forms) require explicit user confirmation via `POST /api/v1/agent/confirm-action`.
  - **Financial Auth Gate (R2)**: Never asks for, stores, or handles UPI PINs, CVVs, OTPs, or bank passwords.
  - **API Key Redaction**: Startup validation and `RedactingLogFilter` ensure secrets/tokens are masked (`********`) and never exposed in logs or responses.

---

## Architecture

```text
+-------------------------------------------------------------------------+
|                           Frontend (Port 3000)                          |
|   frontend/index.html  |  src/app/app.js  |  src/services/api.js        |
|   Safe Markdown Rendering (marked + DOMPurify) & Action Confirm Cards   |
+------------------------------------+------------------------------------+
                                     | HTTP (JSON)
                                     v
+-------------------------------------------------------------------------+
|                       FastAPI Backend (Port 8000)                       |
|   app/api/v1/agent.py   |  documents.py  |  search.py  |  security.py   |
|   - Single-prompt chat, OAuth callback, action confirmation, uploads    |
|   - Startup API key validation & RedactingLogFilter                     |
+------------------------------------+------------------------------------+
                                     |
                                     v
+-------------------------------------------------------------------------+
|                  AI Orchestration Layer (ai_engine/agent/)              |
|                                                                         |
|  [Security Guardrails] -> [Intent Parser] -> [Tool Registry]            |
|                                  |                                      |
|         +------------------------+------------------------+             |
|         v                        v                        v             |
|  [3-Tier Memory]          [Gmail + OCR]            [Document RAG]       |
|  - ShortTermMemory        - OAuth2 Refresh         - PostgreSQL/SQLite  |
|  - FactMemoryStore        - Phishing Check         - DocumentChunk      |
|  - SemanticMemory         - PyMuPDF + RapidOCR     - Filename Citations |
|                                  |                                      |
|                                  v                                      |
|                   [Local LLM: Ollama (qwen2.5:1.5b)]                    |
|              (with grounded deterministic synthesis fallback)           |
+-------------------------------------------------------------------------+
```

---

## Project Structure

```text
lifedesk-ai/
├── frontend/
│   ├── index.html                  # Chat UI entry point (with marked + DOMPurify)
│   ├── public/                     # Static assets (avatar, icons)
│   └── src/
│       ├── app/app.js              # Chat controller, Markdown rendering & action cards
│       ├── services/api.js         # Backend API client
│       └── styles/style.css        # UI theme & responsive chat typography
├── backend/
│   ├── app/
│   │   ├── main.py                 # FastAPI app, CORS, startup key validation
│   │   ├── config.py               # Environment settings
│   │   ├── core/security.py        # API key validation & log redaction filter
│   │   ├── api/v1/                 # REST endpoints (agent, documents, search)
│   │   ├── db/ & models/           # SQLAlchemy async models & Alembic migrations
│   │   └── schemas/                # Pydantic request/response schemas
│   ├── ai_engine/                  # Backend-mirrored AI agent, vault & listeners
│   ├── tests/                      # Pytest suite
│   └── requirements.txt            # Backend Python dependencies
├── ai_engine/                      # Core AI engine (agent, listeners, vault, RAG)
├── .env.example                    # Safe environment variable template
└── README.md
```

---

## Installation & Setup (From GitHub)

### Prerequisites
- **Python 3.11+** (tested on Python 3.13)
- **Ollama** ([ollama.com](https://ollama.com)) for local LLM inference
- **Google Cloud Console OAuth 2.0 Client** *(optional — only needed for live Gmail reading)*

### 1. Clone the Repository
```bash
git clone https://github.com/<your-username>/lifedesk-ai.git
cd lifedesk-ai
```

### 2. Create a Virtual Environment & Install Dependencies
**Windows (PowerShell):**
```powershell
python -m venv backend\venv
& '.\backend\venv\Scripts\python.exe' -m pip install --upgrade pip
& '.\backend\venv\Scripts\python.exe' -m pip install -r backend\requirements.txt
```

**macOS / Linux:**
```bash
python3 -m venv backend/venv
source backend/venv/bin/activate
pip install --upgrade pip
pip install -r backend/requirements.txt
```

### 3. Configure Environment Variables
Copy `.env.example` to `backend/.env` and fill in your own values (never commit `backend/.env` to GitHub):
```powershell
Copy-Item .env.example backend\.env
```
- `DATABASE_URL`: Defaults to `sqlite+aiosqlite:///./lifedesk.db` for instant local setup (or use PostgreSQL via `postgresql+asyncpg://...`).
- *(Optional for Gmail)* Set `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` from Google Cloud Console, and add `http://127.0.0.1:8000/api/v1/agent/mail/callback` to **Authorized redirect URIs**.

### 4. Pull the Local LLM Model (Ollama)
```bash
ollama pull qwen2.5:1.5b
ollama serve
```

---

## Running the Prototype

Open two terminals from the project root:

**Terminal 1 — Start Backend (Port 8000):**
```powershell
cd backend
$env:PYTHONPATH = "$PWD;$PWD\.."
& '.\venv\Scripts\python.exe' -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

**Terminal 2 — Start Frontend (Port 3000):**
```powershell
cd frontend
python -m http.server 3000
```

Open **`http://127.0.0.1:3000`** in your browser to start chatting with LifeDesk AI.

### Connecting Gmail (Optional)
1. Visit `http://127.0.0.1:8000/api/v1/agent/mail/auth-url` and open the returned `auth_url` in your browser.
2. Sign in with your Google account (if your OAuth app is in Testing mode, ensure your account is listed under **Audience > Test users**).
3. Once redirected to `/api/v1/agent/mail/callback`, your encrypted refresh token is stored locally and the agent can read your live inbox and OCR-scan PDF attachments.

### Running Tests
```powershell
$env:PYTHONPATH = "backend;."
& '.\backend\venv\Scripts\python.exe' -m pytest backend\tests -v
```

---

## Acknowledgements & Team

This prototype was built during the **Homingo Hackathon** — a huge thank you to the **Homingo Hackathon** organizers and mentors for encouraging us to push local-first AI agents from concept to a working end-to-end prototype.

- **Frontend**: Designed and built the interactive chat interface, custom character animations, and styling.
- **Backend & AI Integration**: Built the FastAPI service layer, PostgreSQL/SQLite persistence, Google OAuth credential vault, security guardrails, AI orchestration, 3-tier memory, and RapidOCR pipeline.
