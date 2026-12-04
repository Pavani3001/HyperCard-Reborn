# HyperCard Reborn · The AI Knowledge Machine

*From forgotten cards to living intelligence.*

Upload papers and notes (PDF, TXT, Markdown). The app extracts text, builds **knowledge cards** with source quotes and page numbers, connects them in an **interactive graph**, answers questions **with citations**, and lets you run **approved, allowlisted actions** on cards (Knowledge-to-Execution, K2E).

Runs on a normal CPU machine. No paid API, GPU or external service is required.

## Honest AI modes

| Mode | When | What it does |
|---|---|---|
| **Extractive** (default) | No LLM configured | Rules and BM25 build cards, summaries and answers from verbatim sentences. The UI labels it "Extractive (no LLM)". It is not a language model. |
| **LLM** | `LLM_PROVIDER=openai_compatible` | Any OpenAI-compatible server (OpenAI, Ollama, LM Studio). Proposed cards need a quote that exists verbatim in the document, or they are dropped. Answer citations are validated. On failure the app falls back to extractive and says so. |

I tested extractive mode end to end. The LLM path is covered by tests with a fake provider. It has not been run against a real model.

## Quick start (Windows PowerShell; Python 3.12, Node 20+)

```powershell
# 1. Backend
cd backend
python -m venv .venv
.\.venv\Scripts\pip install -r requirements-dev.txt
copy .env.example .env          # optional; defaults work
.\.venv\Scripts\python -m uvicorn app.main:app --port 8000

# 2. Frontend (new terminal)
cd frontend
npm install
copy .env.example .env.local    # NEXT_PUBLIC_API_URL=http://localhost:8000
npm run build ; npm run start   # or: npm run dev
```

Open http://localhost:3000. Click **Load sample stack** on the dashboard (it runs the bundled documents through the real pipeline), or upload your own files.
macOS/Linux: use `.venv/bin/python` and `cp`. The API creates and migrates the SQLite database in `backend/data/` on startup, so data persists across restarts. API docs: http://localhost:8000/docs.

## Enable an LLM (optional)

Edit `backend/.env` (see `.env.example`):

```
LLM_PROVIDER=openai_compatible
LLM_BASE_URL=https://api.openai.com/v1    # or http://localhost:11434/v1 for Ollama
LLM_API_KEY=...                            # not needed for Ollama
LLM_MODEL=gpt-4o-mini
```
Restart the API. The sidebar badge shows the active mode. Keys are read only from the environment and are never sent to actions or logged.

## Tests

```powershell
cd backend ; .\.venv\Scripts\python -m pytest -q          # 65 backend tests (temp DB, real migrations)
cd frontend ; npm run lint ; npm run build                 # type-check + production build
# Browser tests need both servers running:
cd frontend ; npx playwright install chromium ; npm run test:e2e
python scripts/e2e_demo.py                                 # 10-step demo over HTTP against a running API
```

## Features by module

- **Workspace**: stacks, cards (CRUD, duplicate, prev/next navigation, search, type and keyword filters, pagination), version history with restore, card links.
- **Documents**: upload with validation, background processing with status, summary, keywords, entities, text preview, scanned-PDF and empty-file errors, provenance kept after the document is deleted.
- **Card generation**: paper, concept, algorithm, dataset, finding, entity and question cards, each with source quotes and pages. The same concept from two documents is merged into one card with both sources.
- **Graph** (React Flow): zoom/pan, type filters, click to open, drag to link, approve/reject/edit/remove, AI edges are dashed until approved and always carry evidence.
- **Assistant**: BM25 retrieval over passages and cards, graph-path answers for "how are X and Y related", overview and "which papers" intents, numbered citations that open the card or the highlighted source passage, and an explicit "not found" answer.
- **Action Studio**: compare cards, calculate metrics, summarise connected cards, Python experiment template (text only, never executed), export report. Request, then approve, then run, with history and download.
- **History**: activity log, card versions, and possible-contradiction candidates for human review.

## Known limitations

- Extractive card quality is rule-based. Expect some generic concept cards and imperfect relationship labels. Everything is editable and AI relationships need your approval.
- Metrics are parsed from sentences by regex (name, value, unit). Review them before relying on calculation actions.
- Scanned PDFs are rejected with a clear message (no OCR).
- No authentication: one local workspace profile.
- Retrieval is lexical (BM25). Embeddings / pgvector are not implemented.
- PostgreSQL 16 was tested in an isolated container (migrations, API flow, full test suite). The Docker files and Vercel deployment were not tested.
- Action timeouts stop waiting for a slow action but cannot kill its thread. The shipped actions are bounded, pure computations.

## Deployment

`docker compose up --build` builds `backend/Dockerfile` and `frontend/Dockerfile` (untested here). Set `NEXT_PUBLIC_API_URL` at frontend build time to the public API URL and `CORS_ORIGINS` on the API to the public web origin. Mount a volume at `/data` for the database and uploads. Put the API behind HTTPS and add authentication before exposing it to untrusted users.

Vercel Services (Next.js + FastAPI, PostgreSQL, private Blob) is prepared but not deployed or tested on Vercel. Setup, every environment variable and the limits are in [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

More: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), [docs/API.md](docs/API.md), [docs/DEMO.md](docs/DEMO.md), `.kiro/` for steering and specs.
