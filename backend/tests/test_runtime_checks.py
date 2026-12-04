"""Settings that would lose data on Vercel are refused at startup; local/Docker settings are never refused."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from app.config import Settings

BACKEND_DIR = Path(__file__).resolve().parent.parent
PG = "postgresql://user:SECRETPASSWORD@db.example.com:5432/app"


@pytest.fixture()
def env(monkeypatch):
    for name in ("VERCEL", "DATABASE_URL", "STORAGE_BACKEND", "DATA_DIR"):
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def make() -> Settings:
    return Settings(_env_file=None)


def test_local_defaults_have_no_problems(env):
    assert make().runtime_problems() == []


def test_local_sqlite_and_local_storage_are_fine_off_vercel(env):
    env.setenv("STORAGE_BACKEND", "local")
    assert make().runtime_problems() == []


def test_vercel_with_defaults_reports_both_problems(env):
    env.setenv("VERCEL", "1")
    problems = make().runtime_problems()
    assert any("DATABASE_URL" in p for p in problems) and any("STORAGE_BACKEND" in p for p in problems)


def test_vercel_rejects_explicit_sqlite(env):
    env.setenv("VERCEL", "1")
    env.setenv("STORAGE_BACKEND", "blob")
    env.setenv("DATABASE_URL", "sqlite:////tmp/x.db")
    assert any("DATABASE_URL" in p for p in make().runtime_problems())


def test_vercel_with_postgres_and_blob_has_no_problems(env):
    env.setenv("VERCEL", "1")
    env.setenv("STORAGE_BACKEND", "blob")
    env.setenv("DATABASE_URL", PG)
    assert make().runtime_problems() == []


def test_problem_messages_never_contain_the_url(env):
    env.setenv("VERCEL", "1")
    env.setenv("DATABASE_URL", "sqlite:///SECRETPASSWORD.db")
    assert not any("SECRETPASSWORD" in p for p in make().runtime_problems())


@pytest.mark.parametrize("given", ["postgres://u:p@h:5432/d", "postgresql://u:p@h:5432/d"])
def test_postgres_urls_get_the_psycopg_driver(env, given):
    env.setenv("DATABASE_URL", given)
    assert make().effective_database_url == "postgresql+psycopg://u:p@h:5432/d"


def test_startup_on_vercel_with_unsafe_settings_fails_without_leaking_secrets():
    code = "from fastapi.testclient import TestClient\nfrom app.main import app\nwith TestClient(app): pass\n"
    env = {k: v for k, v in os.environ.items() if k not in ("DATABASE_URL", "STORAGE_BACKEND", "DB_SCHEMA")}
    env.update(VERCEL="1", DATA_DIR=tempfile.mkdtemp(prefix="hcr_rt_"), LLM_API_KEY="sk-SECRETKEY")
    proc = subprocess.run([sys.executable, "-c", code], cwd=BACKEND_DIR, env=env, capture_output=True, text=True,
                          timeout=120)
    assert proc.returncode != 0
    assert "DATABASE_URL" in proc.stderr and "STORAGE_BACKEND" in proc.stderr
    assert "sk-SECRETKEY" not in proc.stdout + proc.stderr
