"""PROCESS_INLINE: processing finishes inside the request (serverless), otherwise it is a background task."""
import pytest

from app.config import Settings
from app.config import settings as app_settings
from app.services import documents as doc_svc

from tests.conftest import make_pdf, upload

TEXT = (b"Dijkstra Algorithm\n\nDijkstra's algorithm finds shortest paths in a weighted graph. "
        b"It was published by Edsger Dijkstra in 1959. The algorithm uses a priority queue.\n")


@pytest.fixture()
def vercel_env(monkeypatch):
    for name in ("PROCESS_INLINE", "RUN_MIGRATIONS_ON_STARTUP", "DATA_DIR"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("VERCEL", "1")
    return monkeypatch


# ---- the setting itself

def test_inline_defaults_on_vercel(vercel_env):
    assert Settings(_env_file=None).process_inline is True


def test_inline_defaults_off_locally(monkeypatch):
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.delenv("PROCESS_INLINE", raising=False)
    assert Settings(_env_file=None).process_inline is False


def test_explicit_false_wins_on_vercel(vercel_env):
    vercel_env.setenv("PROCESS_INLINE", "false")
    assert Settings(_env_file=None).process_inline is False


def test_explicit_true_works_locally(monkeypatch):
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.setenv("PROCESS_INLINE", "true")
    assert Settings(_env_file=None).process_inline is True


# ---- behaviour of the endpoints

def test_inline_upload_returns_processed_document(client, monkeypatch):
    monkeypatch.setattr(app_settings, "process_inline", True)
    r = upload(client, "dijkstra.md", TEXT)
    assert r.status_code == 202
    body = r.json()
    assert body["status"] == "processed" and body["card_count"] >= 1 and body["summary"]
    assert body["generated_by"] == "extractive"


def test_inline_upload_failure_is_reported_in_the_response(client, monkeypatch):
    monkeypatch.setattr(app_settings, "process_inline", True)
    r = upload(client, "blank.pdf", make_pdf([""]))
    assert r.status_code == 202
    assert r.json()["status"] == "failed" and "text" in r.json()["error"].lower()


def test_default_upload_responds_before_processing(client, monkeypatch):
    """Local/Docker behaviour is unchanged: the 202 body is the freshly uploaded row, processing follows."""
    monkeypatch.setattr(app_settings, "process_inline", False)
    r = upload(client, "dijkstra.md", TEXT)
    assert r.status_code == 202 and r.json()["status"] == "uploaded"
    # The background task has run by now (TestClient waits for it).
    assert client.get(f"/api/documents/{r.json()['id']}").json()["status"] == "processed"


def test_inline_does_not_queue_a_background_task(client, monkeypatch):
    calls = []
    monkeypatch.setattr(app_settings, "process_inline", True)
    real = doc_svc.process_document
    monkeypatch.setattr(doc_svc, "process_document", lambda doc_id: (calls.append(doc_id), real(doc_id))[1])
    r = upload(client, "dijkstra.md", TEXT)
    assert calls == [r.json()["id"]]  # processed exactly once, not again after the response


def test_inline_reprocess_returns_the_result(client, monkeypatch):
    monkeypatch.setattr(app_settings, "process_inline", True)
    failed = upload(client, "blank.pdf", make_pdf([""])).json()
    assert failed["status"] == "failed"
    r = client.post(f"/api/documents/{failed['id']}/reprocess")
    assert r.status_code == 202 and r.json()["status"] == "failed"  # still blank, but it ran inline


def test_reprocess_default_stays_background(client, monkeypatch):
    monkeypatch.setattr(app_settings, "process_inline", False)
    failed = upload(client, "blank.pdf", make_pdf([""])).json()
    r = client.post(f"/api/documents/{failed['id']}/reprocess")
    assert r.status_code == 202 and r.json()["status"] == "uploaded"
