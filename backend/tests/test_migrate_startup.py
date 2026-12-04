"""Startup migration handling, reference-data race handling, and the Vercel project configuration files."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest
from sqlalchemy.exc import IntegrityError

from app import main as app_main
from app import migrate

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BACKEND_DIR.parent


def run_py(code_or_args: list[str], **env_overrides):
    """Runs Python in a clean subprocess with its own temporary SQLite database."""
    env = {k: v for k, v in os.environ.items() if k not in ("VERCEL", "DATABASE_URL", "DB_SCHEMA")}
    env.update(DATA_DIR=tempfile.mkdtemp(prefix="hcr_mig_"), LLM_PROVIDER="none")
    env.update(env_overrides)
    return subprocess.run([sys.executable, *code_or_args], cwd=BACKEND_DIR, env=env, capture_output=True, text=True,
                          timeout=120)


# ---- migrate module

def test_test_database_is_at_head(client):
    assert migrate.schema_problem() is None


def test_lock_key_fits_postgres_bigint():
    assert 0 < migrate.MIGRATION_LOCK_KEY < 2**63


def test_fresh_database_reports_missing_schema():
    proc = run_py(["-c", "from app import migrate; print(migrate.schema_problem())"])
    assert proc.returncode == 0, proc.stderr[-800:]
    assert "no schema" in proc.stdout and "app.migrate" in proc.stdout


def test_migrate_command_upgrades_to_head():
    data = tempfile.mkdtemp(prefix="hcr_mig_")
    assert run_py(["-m", "app.migrate"], DATA_DIR=data).returncode == 0
    check = run_py(["-c", "from app import migrate; print(migrate.schema_problem())"], DATA_DIR=data)
    assert check.stdout.strip().endswith("None"), check.stderr[-800:]


def test_migrate_command_is_repeatable():
    data = tempfile.mkdtemp(prefix="hcr_mig_")
    assert run_py(["-m", "app.migrate"], DATA_DIR=data).returncode == 0
    assert run_py(["-m", "app.migrate"], DATA_DIR=data).returncode == 0


_START = "from fastapi.testclient import TestClient\nfrom app.main import app\nwith TestClient(app) as c:\n    print(c.get('/api/health').status_code)\n"


def test_startup_refuses_unmigrated_database_when_migrations_disabled():
    proc = run_py(["-c", _START], RUN_MIGRATIONS_ON_STARTUP="false")
    assert proc.returncode != 0
    assert "app.migrate" in proc.stderr


def test_startup_accepts_migrated_database_when_migrations_disabled():
    data = tempfile.mkdtemp(prefix="hcr_mig_")
    assert run_py(["-m", "app.migrate"], DATA_DIR=data).returncode == 0
    proc = run_py(["-c", _START], DATA_DIR=data, RUN_MIGRATIONS_ON_STARTUP="false")
    assert proc.returncode == 0, proc.stderr[-800:]
    assert proc.stdout.strip().endswith("200")


def test_startup_migrates_by_default():
    proc = run_py(["-c", _START])
    assert proc.returncode == 0, proc.stderr[-800:]
    assert proc.stdout.strip().endswith("200")


def test_vercel_defaults_to_checking_not_migrating():
    """On Vercel RUN_MIGRATIONS_ON_STARTUP defaults to false (the check path above then applies)."""
    code = ("from app.config import settings\nprint(settings.run_migrations_on_startup)\n")
    proc = run_py(["-c", code], VERCEL="1", DATABASE_URL="postgresql://u:p@localhost:1/x", STORAGE_BACKEND="blob")
    assert proc.returncode == 0, proc.stderr[-800:]
    assert proc.stdout.strip() == "False"


# ---- concurrent cold starts racing on the reference rows

def test_reference_data_retries_once_after_losing_the_race(monkeypatch):
    calls = {"n": 0}
    real = app_main.workspace.ensure_profile

    def flaky(db):
        calls["n"] += 1
        if calls["n"] == 1:
            raise IntegrityError("INSERT profile", {}, Exception("duplicate key"))
        return real(db)

    monkeypatch.setattr(app_main.workspace, "ensure_profile", flaky)
    app_main.init_reference_data()
    assert calls["n"] == 2


def test_reference_data_gives_up_after_a_second_failure(monkeypatch):
    def always(db):
        raise IntegrityError("INSERT profile", {}, Exception("duplicate key"))

    monkeypatch.setattr(app_main.workspace, "ensure_profile", always)
    with pytest.raises(IntegrityError):
        app_main.init_reference_data()


def test_reference_data_does_not_swallow_other_errors(monkeypatch):
    def boom(db):
        raise RuntimeError("disk on fire")

    monkeypatch.setattr(app_main.workspace, "ensure_profile", boom)
    with pytest.raises(RuntimeError):
        app_main.init_reference_data()


# ---- Vercel project files

@pytest.fixture(scope="module")
def vercel():
    return json.loads((REPO_DIR / "vercel.json").read_text(encoding="utf-8"))


def test_vercel_services_have_existing_roots(vercel):
    assert set(vercel["services"]) == {"frontend", "backend"}
    for svc in vercel["services"].values():
        assert (REPO_DIR / svc["root"]).is_dir()
    assert (REPO_DIR / vercel["services"]["frontend"]["root"] / "package.json").is_file()
    assert (REPO_DIR / vercel["services"]["backend"]["root"] / "requirements.txt").is_file()


def test_vercel_api_routes_to_backend_before_the_frontend_catch_all(vercel):
    rules = vercel["rewrites"]
    assert [r["destination"]["service"] for r in rules] == ["backend", "frontend"]
    assert rules[0]["source"] == "/api/(.*)" and rules[1]["source"] == "/(.*)"


def test_vercel_backend_path_matches_the_app_routes(vercel):
    """Services receive the original path, so the app must serve /api/... itself (it mounts every router at /api)."""
    from app.main import app

    paths = set(app.openapi()["paths"])
    assert "/api/health" in paths and all(p.startswith("/api/") for p in paths)
    module, attr = vercel["services"]["backend"]["entrypoint"].split(":")
    assert (BACKEND_DIR / (module.replace(".", "/") + ".py")).is_file() and attr == "app"
    assert all(key in {"app/main.py"} for key in vercel["services"]["backend"]["functions"])
    assert (BACKEND_DIR / "app" / "main.py").is_file()


def test_vercel_json_has_no_top_level_build_keys(vercel):
    """With `services`, build and runtime fields belong inside a service, not at the top level."""
    for key in ("functions", "installCommand", "buildCommand", "devCommand", "ignoreCommand", "outputDirectory",
                "framework"):
        assert key not in vercel


def test_vercelignore_excludes_secrets_and_local_state():
    lines = {ln.strip() for ln in (REPO_DIR / ".vercelignore").read_text(encoding="utf-8").splitlines()}
    for needed in ("backend/.env", "backend/data", "backend/.venv", "frontend/.env.local", "frontend/node_modules"):
        assert needed in lines


def test_python_version_pin_matches_the_docker_image():
    assert (BACKEND_DIR / ".python-version").read_text().strip() == "3.12"
    assert "python:3.12" in (BACKEND_DIR / "Dockerfile").read_text()


def test_samples_directory_is_found():
    from app.routers.documents import SAMPLES_DIR

    assert SAMPLES_DIR.is_dir() and any(SAMPLES_DIR.glob("*.md"))
