# Technology and architecture guidance

## Stack
- Backend: Python 3.12, FastAPI, SQLAlchemy 2.x, Alembic, PyMuPDF (`import pymupdf`), httpx.
- Frontend: Next.js (App Router), React, TypeScript, Tailwind CSS v4, `@xyflow/react` (React Flow).
- Database: SQLite by default (zero setup, persisted at `backend/data/`). Schema uses portable types so
  `DATABASE_URL` can point to PostgreSQL. Postgres is not part of the tested path.
- Retrieval: local BM25 over document chunks and cards. No GPU and no model download are needed.
  pgvector is the documented upgrade path for embeddings; it is not implemented.
- LLM: `app/services/llm.py` defines a provider interface. `none` (extractive mode) and
  `openai_compatible` (OpenAI, Ollama, LM Studio, etc.) are implemented. Configuration is env-only.

## Backend layout
`app/routers/*` (HTTP only, thin) -> `app/services/*` (logic) -> `app/models.py` (ORM).
`app/schemas.py` holds Pydantic request/response models. Migrations live in `backend/alembic/versions`.
Schema changes always get a new Alembic revision; never rely on `create_all` outside tests.

## Rules
- All list endpoints are paginated (`limit`, `offset`) and return `{items, total, limit, offset}`.
- Every mutation of cards, relationships, documents or executions writes an `activity_log` row.
- Every card mutation writes a `card_versions` snapshot.
- Uploads: allowlist extensions (`.pdf .txt .md .markdown`), check size, check PDF magic bytes, store under a
  random UUID name, never use the client filename as a path.
- Actions: pure functions registered in `app/services/actions.py`. They receive plain dict snapshots (no DB
  session, no settings, no env) and run in a worker thread with a timeout after explicit approval.
  Never `exec`/`eval` model output.
- Secrets live in `.env` only. `.env.example` documents them. Never log keys.
- Dates are stored as naive UTC and serialised with a `Z` suffix.

## Testing
- Backend: `cd backend; .venv\Scripts\python -m pytest -q`. Tests use a temp SQLite DB and run the real migrations.
- Frontend: `cd frontend; npm run lint; npm run build`.
- Do not claim a test passed unless it was run in the current change.
