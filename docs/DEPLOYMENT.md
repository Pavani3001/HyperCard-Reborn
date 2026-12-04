# Deployment

Two supported targets: **Docker / local** (SQLite, files on a volume; the tested default) and **Vercel Services**
(Next.js + FastAPI in one project, PostgreSQL, private Vercel Blob). Nothing here has been deployed yet. See
"Verification status" at the end for what was and was not tested.

## Vercel Services layout

The root `vercel.json` defines two services on one domain:

| Service | Root | Receives |
|---|---|---|
| `frontend` (Next.js) | `frontend/` | everything except `/api/*` |
| `backend` (FastAPI, entrypoint `app.main:app`) | `backend/` | `/api/*` |

Services receive the original request path, and the app already serves every route under `/api`, so no path rewriting
is needed. The browser calls same-origin `/api/...`: for Vercel builds `frontend/next.config.ts` sets
`NEXT_PUBLIC_API_URL` to an empty string unless you set it yourself, so leave it unset on Vercel and CORS is not involved.
`.vercelignore` keeps local databases, uploads, virtualenvs and `.env` files out of the upload.

## Setup steps (once per project)

1. Create a PostgreSQL database (Vercel Marketplace or any provider) and set `DATABASE_URL`.
2. Create a **private** Vercel Blob store, connect it to the project, and set `STORAGE_BACKEND=blob`.
3. Set the other variables below as needed. Never commit values; use the Vercel dashboard or `vercel env`.
4. Create the schema once: `cd backend; python -m app.migrate` with `DATABASE_URL` pointing at the target database.
   Alternatively set `RUN_MIGRATIONS_ON_STARTUP=true` and let the first request migrate (safe, see below).
5. Deploy from a preview branch first.

## Environment variables

Backend (Vercel project settings, or `backend/.env` locally; `backend/.env.example` is the template):

| Variable | Default | Vercel | Purpose |
|---|---|---|---|
| `DATABASE_URL` | SQLite in `DATA_DIR` | **required**, PostgreSQL | `postgres://` and `postgresql://` are rewritten to the `psycopg` driver. Use a pooled connection string (e.g. Supabase port 6543; prepared statements are disabled automatically for that port). SQLite is refused on Vercel. |
| `DB_SCHEMA` | empty | optional | PostgreSQL schema (lowercase identifier) used as `search_path`. |
| `STORAGE_BACKEND` | `local` | **required**: `blob` | Where original uploads live. `local` is refused on Vercel because the disk is temporary. |
| `BLOB_STORE_ID` | | with Blob + OIDC | Set by Vercel when a Blob store is connected. |
| `BLOB_READ_WRITE_TOKEN` | | alternative to OIDC | Read-write token of the private store. `VERCEL_BLOB_READ_WRITE_TOKEN` is accepted as an alternate name. |
| `DATA_DIR` | `backend/data` (Docker image: `/data`; Vercel: `/tmp/hypercard`) | leave unset | Scratch space on Vercel. An explicit value always wins. |
| `PROCESS_INLINE` | `false` (`true` on Vercel) | leave unset | `true` = process an upload inside its request so the work cannot be cut off after the response. |
| `RUN_MIGRATIONS_ON_STARTUP` | `true` (`false` on Vercel) | see step 4 | `false` = verify only: the app refuses to start if the schema is not at head. |
| `MAX_UPLOAD_MB` | `25` | see limits | Upload size cap checked by the app. |
| `CORS_ORIGINS` | localhost:3000 | not needed | Only for a frontend on a different origin. |
| `LLM_PROVIDER`, `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`, `LLM_TIMEOUT_S` | `none` | optional | `none` = extractive mode. The key is a secret: set it only in the dashboard. |
| `ACTION_TIMEOUT_S`, `ACTION_MAX_CARDS` | `10`, `25` | optional | K2E limits. |
| `LOG_LEVEL` | `INFO` | optional | Database URLs and keys are never logged. |

System variable: `VERCEL` (set by Vercel to `1`) switches on the defaults marked above. An explicit variable always overrides them.

Frontend:

| Variable | Default | Vercel | Purpose |
|---|---|---|---|
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000` | **leave unset** (same-origin `/api`) | Build-time API base URL. Docker passes it as a build argument. |

Startup refuses to run on Vercel with SQLite or `STORAGE_BACKEND=local`, with a message that names the variable but never its value.

## Migrations and concurrent cold starts

On PostgreSQL every migration run first takes `pg_advisory_xact_lock`, inside the migration transaction, before Alembic
reads or creates `alembic_version`. Instances that start together queue behind the first; the others then find the
schema at head and do nothing. The lock is released at commit or rollback, so it also works through a transaction-mode
pooler. The default profile row and the action definitions are also created at startup; an instance that loses that
race catches the duplicate-key error and retries once.

## Limits to plan for

- **Request body size.** Vercel Functions reject request bodies above about 4.5 MB (HTTP 413) before the app sees them.
  `MAX_UPLOAD_MB` cannot raise that. Larger PDFs need a client-side upload to Blob, which is not implemented.
- **Duration.** With `PROCESS_INLINE=true`, extraction and card generation run inside the upload request.
  `vercel.json` sets `maxDuration` to 300 seconds for the backend function; confirm your plan allows it.
- **Sample stack.** The service root is `backend/`, so the repo-level `samples/` folder is not in the function bundle.
  `POST /api/sample/load` looks in `backend/samples/` first and answers 404 with a clear message when neither exists.
  Copy the sample files into `backend/samples/` to enable it on Vercel (this changes nothing for Docker).
- **No authentication.** Anyone who can reach the URL can read and change data. Enable Vercel Deployment Protection or add authentication before sharing it.
- **Action timeouts** stop waiting for a slow action but cannot kill its thread.

## Docker / local

Unchanged: `docker compose up --build`, SQLite on the `hypercard-data` volume, background processing, migrations at
startup. None of the new variables need to be set.

## Verification status

- Backend tests (SQLite): run in this change, see the final report.
- PostgreSQL 16: migrations, six concurrent migrators, the full API flow and the whole existing test suite were run
  against a throwaway container (no volume, random port, removed afterwards) in uniquely named schemas.
  Re-run with `PG_TEST_ADMIN_URL=postgresql://user:password@host:port/db` pointing at a **throwaway** server:
  `python -m pytest tests/test_postgres_isolated.py`. The test creates and drops only its own schema.
- Vercel Services routing, the Blob store with real credentials, and `maxDuration` have **not** been tested.
  `vercel.json` follows the Services documentation but has not been run through `vercel dev` or a deployment.
- Docker images were not rebuilt in this change.
