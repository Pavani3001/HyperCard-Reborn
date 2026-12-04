# Architecture

```
Browser (Next.js, React Flow)  --REST/JSON-->  FastAPI  -->  services  -->  SQLAlchemy  -->  SQLite (or other SQL DB)
                                                  |                                         backend/data/uploads (files)
                                                  +--> optional OpenAI-compatible LLM (httpx)
```

## Stack and why

| Choice | Reason |
|---|---|
| FastAPI + SQLAlchemy 2 + Alembic | Typed validation, OpenAPI docs, real migrations. |
| SQLite default | No local PostgreSQL was available and a hackathon demo should start with one command. Portable column types keep `DATABASE_URL` swap possible. |
| BM25 instead of pgvector | CPU-only, no model download, deterministic, explainable. Embeddings are the upgrade path. |
| PyMuPDF | Fast text extraction with page numbers. |
| Pluggable LLM | Provider interface in `services/llm.py`; extractive mode is a first-class, labelled fallback. |
| Next.js + Tailwind + React Flow | Requested stack. Pages are client components calling the REST API. |

## Backend modules (`backend/app`)

- `routers/` thin HTTP layer: `workspace` (stacks, cards, relationships, graph), `documents`, `assistant`, `actions`, `system` (health, dashboard, activity, search, conflicts).
- `services/extraction.py` validates types, extracts pages, de-hyphenates, chunks by paragraph keeping page numbers.
- `services/cardgen.py` extractive and LLM analysis into card drafts with quotes. LLM quotes must match the source text.
- `services/documents.py` upload validation and the pipeline: extract, chunk, analyse, create or merge cards, attach sources, suggest relationships, log activity.
- `services/relations.py` dedupe (one edge per card pair), no self loops, evidence-backed suggestions: structural (paper to finding), same-sentence co-occurrence (max 4 per card), cross-document similarity.
- `services/assistant.py` retrieval, intent handling, graph path search, citation building, optional LLM synthesis with citation validation.
- `services/actions.py` allowlisted action registry, parameter validation, approval state machine, thread-pool run with timeout, result cap.
- `services/conflicts.py` candidate contradictions (different documents, similar claims, different numbers or opposite polarity).

## Data model (migration `0001_initial_schema`)

`profiles`, `stacks`, `documents`, `document_chunks`, `cards` (with JSON `keywords` and structured `data`), `source_references` (document name is copied so provenance survives document deletion), `card_versions`, `relationships` (status, origin, evidence, confidence), `conversations`, `messages` (citations as JSON), `action_definitions`, `action_executions`, `activity_log`.

## Security notes

- Upload: extension allowlist, size limit with bounded read, magic-byte check for PDFs, binary check for text, random stored names, client path stripped.
- Documents are served inline with `nosniff`. The UI renders text with React (no `innerHTML`).
- Actions never execute model or document content. They receive plain dict snapshots (no DB session, settings or env), need explicit approval, and have a time limit.
- Secrets only come from the environment. LLM errors log the exception type, not the request.
- No authentication or rate limiting: add both before any public deployment.

## Trade-offs

- Lexical retrieval misses synonyms. Extractive cards are noisy. Both are why every AI item shows its evidence and can be edited or rejected.
- Background processing uses FastAPI background tasks, not a job queue. A restart during processing leaves a document in `processing`.
