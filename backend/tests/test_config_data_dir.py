from pathlib import Path

import pytest

from app.config import BACKEND_DIR, Settings, running_on_vercel


@pytest.fixture()
def env(monkeypatch):
    """Start from a clean environment for the variables under test (conftest sets DATA_DIR for the whole run)."""
    monkeypatch.delenv("DATA_DIR", raising=False)
    monkeypatch.delenv("VERCEL", raising=False)
    return monkeypatch


def make() -> Settings:
    return Settings(_env_file=None)  # ignore backend/.env so results do not depend on the developer machine


@pytest.mark.parametrize("value", ["1", "true", "TRUE", "yes", " 1 "])
def test_vercel_detected(env, value):
    env.setenv("VERCEL", value)
    assert running_on_vercel() is True


@pytest.mark.parametrize("value", ["", "0", "false", "no"])
def test_vercel_not_detected(env, value):
    env.setenv("VERCEL", value)
    assert running_on_vercel() is False


def test_vercel_default_is_tmp(env):
    env.setenv("VERCEL", "1")
    assert make().data_dir == Path("/tmp/hypercard")


def test_local_default_is_backend_data(env):
    assert make().data_dir == BACKEND_DIR / "data"


def test_docker_default_unchanged(env):
    # The Dockerfile sets DATA_DIR=/data and does not set VERCEL.
    env.setenv("DATA_DIR", "/data")
    assert make().data_dir == Path("/data")


def test_explicit_data_dir_overrides_default(env, tmp_path):
    env.setenv("DATA_DIR", str(tmp_path))
    assert make().data_dir == tmp_path


def test_explicit_data_dir_overrides_vercel(env, tmp_path):
    env.setenv("VERCEL", "1")
    env.setenv("DATA_DIR", str(tmp_path))
    assert make().data_dir == tmp_path
