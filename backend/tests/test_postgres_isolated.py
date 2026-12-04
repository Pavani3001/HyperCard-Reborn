"""Opt-in PostgreSQL compatibility tests. Skipped unless PG_TEST_ADMIN_URL is set.

    PG_TEST_ADMIN_URL=postgresql://user:password@host:port/dbname   (a THROWAWAY server, never a real database)

Isolation: every test run creates one uniquely named schema (hcr_t_<random>), points the app at it through
DB_SCHEMA, and drops only that schema afterwards. The app runs in subprocesses, so the SQLite engine used by the
rest of the test suite is untouched. No other schema, table, container or volume is read or modified.
Credentials are never printed: subprocess output is checked to not contain the password.
"""
import json
import os
import subprocess
import sys
import tempfile
import uuid
from dataclasses import dataclass, field
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from sqlalchemy.engine import make_url

ADMIN_URL = (os.environ.get("PG_TEST_ADMIN_URL") or "").strip()
BACKEND_DIR = Path(__file__).resolve().parent.parent


def skip_reason(url: str) -> str | None:
    if not url:
        return "PG_TEST_ADMIN_URL not set (real PostgreSQL tests are opt-in)"
    try:
        backend = make_url(url).get_backend_name()
    except Exception:
        return "PG_TEST_ADMIN_URL is not a valid database URL"
    return None if backend == "postgresql" else "PG_TEST_ADMIN_URL must be a PostgreSQL URL"


def test_skip_reason_logic():
    assert "opt-in" in skip_reason("")
    assert "PostgreSQL" in skip_reason("sqlite:///x.db")
    assert "valid" in skip_reason("not a url")
    assert skip_reason("postgresql://u:p@localhost:5432/d") is None


pytestmark_pg = pytest.mark.skipif(skip_reason(ADMIN_URL) is not None, reason=skip_reason(ADMIN_URL) or "enabled")


def _driver_url(url: str) -> str:
    u = make_url(url)
    return u.set(drivername="postgresql+psycopg").render_as_string(hide_password=False)


@dataclass(frozen=True)
class Target:
    url: str = field(repr=False)  # contains the password: keep it out of pytest failure output
    schema: str


@pytest.fixture()
def pg_schema():
    """Yields a Target. Creates and finally drops ONE uniquely named schema."""
    import psycopg

    schema = "hcr_t_" + uuid.uuid4().hex[:12]
    u = make_url(ADMIN_URL)
    conninfo = dict(host=u.host, port=u.port, user=u.username, password=u.password, dbname=u.database)
    with psycopg.connect(**conninfo, autocommit=True) as conn:
        conn.execute(f'CREATE SCHEMA "{schema}"')
    try:
        yield Target(_driver_url(ADMIN_URL), schema)
    finally:
        with psycopg.connect(**conninfo, autocommit=True) as conn:
            conn.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')


def _run(args: list[str], url: str, schema: str, extra: dict | None = None, timeout: int = 180):
    env = {k: v for k, v in os.environ.items() if k not in ("VERCEL", "DATABASE_URL", "DB_SCHEMA", "DATA_DIR")}
    env.update(DATABASE_URL=url, DB_SCHEMA=schema, DATA_DIR=tempfile.mkdtemp(prefix="hcr_pg_"), LLM_PROVIDER="none",
               RUN_MIGRATIONS_ON_STARTUP="true", PROCESS_INLINE="true", PYTHONIOENCODING="utf-8")
    env.update(extra or {})
    return subprocess.run([sys.executable, *args], cwd=BACKEND_DIR, env=env, capture_output=True, text=True,
                          timeout=timeout)


def _no_secret(proc: subprocess.CompletedProcess):
    password = make_url(ADMIN_URL).password
    if password:
        assert password not in (proc.stdout or "") + (proc.stderr or "")


@pytestmark_pg
def test_migrations_apply_on_postgres(pg_schema):
    url, schema = pg_schema.url, pg_schema.schema
    proc = _run(["-m", "app.migrate"], url, schema)
    _no_secret(proc)
    assert proc.returncode == 0, proc.stderr[-1500:]
    check = _run(["-c", "from app import migrate; print(migrate.schema_problem())"], url, schema)
    assert check.returncode == 0 and check.stdout.strip().endswith("None"), check.stderr[-1500:]


@pytestmark_pg
def test_concurrent_cold_starts_do_not_conflict(pg_schema):
    """Several processes migrate the same empty schema at once. Without the advisory lock they race on
    alembic_version and on CREATE TABLE; with it every one of them exits 0 and the schema is at head."""
    url, schema = pg_schema.url, pg_schema.schema
    with ThreadPoolExecutor(max_workers=6) as pool:
        procs = list(pool.map(lambda _: _run(["-m", "app.migrate"], url, schema), range(6)))
    for p in procs:
        _no_secret(p)
    failures = [p.stderr[-800:] for p in procs if p.returncode != 0]
    assert not failures, failures[:1]
    check = _run(["-c", "from app import migrate; print(migrate.schema_problem())"], url, schema)
    assert check.stdout.strip().endswith("None"), check.stderr[-1500:]


_APP_SCRIPT = r"""
import json, sys
from fastapi.testclient import TestClient
from app.main import app

out = {}
with TestClient(app) as c:                       # lifespan: migrate, ensure_profile, sync_definitions
    out["health"] = c.get("/api/health").status_code
    text = ("Dijkstra Algorithm\n\nDijkstra's algorithm finds shortest paths in a graph. "
            "It was published by Edsger Dijkstra in 1959. The algorithm uses a priority queue.\n").encode()
    r = c.post("/api/documents", files={"file": ("notes.md", text)})
    out["upload"] = [r.status_code, r.json()["status"]]
    doc_id = r.json()["id"]
    out["cards"] = c.get("/api/cards").json()["total"]
    out["dashboard"] = c.get("/api/dashboard").status_code
    out["search"] = c.get("/api/cards", params={"q": "dijkstra"}).status_code
    out["ask"] = c.post("/api/assistant/ask", json={"question": "What does Dijkstra's algorithm do?"}).status_code
    out["file"] = c.get(f"/api/documents/{doc_id}/file").status_code
    out["delete"] = c.delete(f"/api/documents/{doc_id}").status_code
    out["actions"] = len(c.get("/api/actions").json())
print("RESULT " + json.dumps(out))
"""


@pytestmark_pg
def test_app_end_to_end_on_postgres(pg_schema):
    """The real app on PostgreSQL: lifespan, inline processing, JSON columns, aggregates, assistant, file, delete."""
    url, schema = pg_schema.url, pg_schema.schema
    proc = _run(["-c", _APP_SCRIPT], url, schema)
    _no_secret(proc)
    assert proc.returncode == 0, proc.stderr[-2000:]
    line = next(ln for ln in proc.stdout.splitlines() if ln.startswith("RESULT "))
    out = json.loads(line[len("RESULT "):])
    assert out["health"] == 200
    assert out["upload"] == [202, "processed"]
    assert out["cards"] >= 1
    assert out["dashboard"] == 200 and out["search"] == 200 and out["ask"] == 200
    assert out["file"] == 200 and out["delete"] == 204
    assert out["actions"] >= 1


@pytestmark_pg
def test_startup_refuses_unmigrated_postgres_when_migrations_disabled(pg_schema):
    url, schema = pg_schema.url, pg_schema.schema
    script = "from fastapi.testclient import TestClient\nfrom app.main import app\nwith TestClient(app): pass\n"
    proc = _run(["-c", script], url, schema, extra={"RUN_MIGRATIONS_ON_STARTUP": "false"})
    _no_secret(proc)
    assert proc.returncode != 0
    assert "app.migrate" in proc.stderr


def test_real_pg_tests_report_skipped_without_url():
    """Without PG_TEST_ADMIN_URL the real tests are reported as skipped, not silently passed."""
    env = {k: v for k, v in os.environ.items() if k != "PG_TEST_ADMIN_URL"}
    proc = subprocess.run([sys.executable, "-m", "pytest", "-q", "-rs", "-p", "no:cacheprovider",
                           "tests/test_postgres_isolated.py", "-k", "migrations_apply_on_postgres"],
                          cwd=BACKEND_DIR, env=env, capture_output=True, text=True, timeout=120)
    assert "1 skipped" in proc.stdout, proc.stdout[-800:]
    assert "PG_TEST_ADMIN_URL" in proc.stdout
