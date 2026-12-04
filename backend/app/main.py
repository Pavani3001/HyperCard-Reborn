import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError

from . import migrate
from .config import settings
from .db import SessionLocal
from .routers import actions, assistant, documents, system, workspace
from .services import actions as action_svc

logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("hypercard")


def run_migrations() -> None:
    migrate.upgrade()


def init_reference_data() -> None:
    """Creates the default profile and syncs action definitions.

    Concurrent cold starts on PostgreSQL can both find the rows missing and both insert them; the loser gets an
    IntegrityError. That is harmless (the other instance wrote the same rows), so roll back and run once more.
    """
    for attempt in (1, 2):
        try:
            with SessionLocal() as db:
                workspace.ensure_profile(db)
                db.commit()
                action_svc.sync_definitions(db)
            return
        except IntegrityError:
            if attempt == 2:
                raise
            log.info("Another instance initialised the reference data first; retrying once")


@asynccontextmanager
async def lifespan(_: FastAPI):
    problems = settings.runtime_problems()
    if problems:  # e.g. SQLite on Vercel's temporary disk would silently lose data
        raise RuntimeError(" ".join(problems))
    if settings.run_migrations_on_startup:
        run_migrations()
    else:
        problem = migrate.schema_problem()
        if problem:
            raise RuntimeError(problem)
    init_reference_data()
    log.info("HyperCard Reborn API ready (db=%s)", make_url(settings.effective_database_url).get_backend_name())
    yield

app = FastAPI(title="HyperCard Reborn API", version="1.0.0",
              description="From forgotten cards to living intelligence. Knowledge-to-Execution backend.", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_list, allow_methods=["*"], allow_headers=["*"])

for r in (system.router, workspace.router, documents.router, assistant.router, actions.router):
    app.include_router(r, prefix="/api")


@app.exception_handler(RequestValidationError)
async def validation_handler(_: Request, exc: RequestValidationError):
    msgs = []
    for e in exc.errors():
        loc = ".".join(str(x) for x in e["loc"] if x not in ("body", "query", "path"))
        msgs.append(f"{loc}: {e['msg']}" if loc else e["msg"])
    return JSONResponse(status_code=422, content={"detail": "; ".join(msgs) or "Invalid request"})


@app.exception_handler(Exception)
async def unhandled(_: Request, exc: Exception):
    log.exception("Unhandled error")
    return JSONResponse(status_code=500, content={"detail": "Internal server error. See server logs."})
