"""Non-local (Vercel Blob) storage path, exercised with an in-memory fake. No network calls are made.

The fake replaces put_blob/get_blob/delete_blob in `vercel.blob.sync` (storage.py imports them lazily).
The real BlobNotFoundError class is reused so the `except BlobNotFoundError` branches run for real.
"""
from types import SimpleNamespace

import pytest
from vercel.blob.sync import BlobNotFoundError

from app import models as m
from app.config import settings
from app.db import SessionLocal
from app.services import storage

from .conftest import make_pdf, upload

TEXT = (
    "Graph Neural Networks for Robot Planning\n\n"
    "Graph neural networks (GNNs) pass messages between nodes to model relations. "
    "We evaluate GNN planners on the RoboNav dataset and report a success rate of 91.2 percent. "
    "The planner outperforms the baseline by 6.5 points on long horizon tasks.\n"
).encode()


class FakeBlob:
    def __init__(self):
        self.objects: dict[str, bytes] = {}
        self.calls: list[tuple] = []
        self.fail_on: dict[str, Exception] = {}

    def _maybe_fail(self, op):
        if op in self.fail_on:
            raise self.fail_on[op]

    def put_blob(self, pathname, body, *, access, content_type=None, **kw):
        self.calls.append(("put", pathname, access, content_type))
        self._maybe_fail("put")
        self.objects[pathname] = bytes(body)
        return SimpleNamespace(pathname=pathname)

    def get_blob(self, url_or_pathname, *, access):
        self.calls.append(("get", url_or_pathname, access))
        self._maybe_fail("get")
        if url_or_pathname not in self.objects:
            raise BlobNotFoundError()
        return SimpleNamespace(body=self.objects[url_or_pathname])

    def delete_blob(self, url_or_pathname, **kw):
        self.calls.append(("delete", url_or_pathname))
        self._maybe_fail("delete")
        if url_or_pathname not in self.objects:
            raise BlobNotFoundError()
        del self.objects[url_or_pathname]


@pytest.fixture()
def blob(monkeypatch):
    import vercel.blob.sync as sdk

    fake = FakeBlob()
    monkeypatch.setattr(sdk, "put_blob", fake.put_blob)
    monkeypatch.setattr(sdk, "get_blob", fake.get_blob)
    monkeypatch.setattr(sdk, "delete_blob", fake.delete_blob)
    monkeypatch.setattr(settings, "storage_backend", "blob")
    return fake


def _stored_name(doc_id: int) -> str:
    with SessionLocal() as db:
        return db.get(m.Document, doc_id).stored_name


def _local_files() -> set[str]:
    d = settings.upload_dir
    return {p.name for p in d.iterdir()} if d.exists() else set()


# ---- success paths

def test_blob_upload_stores_private_object_and_not_on_disk(client, stack, blob):
    before = _local_files()
    r = upload(client, "paper.md", TEXT, stack["id"])
    assert r.status_code in (200, 201, 202)
    name = _stored_name(r.json()["id"])
    key = storage.BLOB_PREFIX + name
    assert blob.objects[key] == TEXT
    put = next(c for c in blob.calls if c[0] == "put")
    assert put[1] == key and put[2] == "private" and put[3] == "text/plain"
    assert _local_files() == before  # nothing written to the upload dir


def test_blob_upload_is_processed_from_blob_and_temp_file_is_removed(client, stack, blob, monkeypatch):
    seen = []
    real = storage.materialize

    def spy(name):
        cm = real(name)

        class Wrap:
            def __enter__(self_):
                p = cm.__enter__()
                seen.append(p)
                return p

            def __exit__(self_, *a):
                return cm.__exit__(*a)

        return Wrap()

    monkeypatch.setattr(storage, "materialize", spy)
    r = upload(client, "paper.md", TEXT, stack["id"])
    doc = client.get(f"/api/documents/{r.json()['id']}").json()
    assert doc["status"] == "processed", doc.get("error")
    assert seen and not seen[0].exists()  # temp copy cleaned up
    assert settings.upload_dir not in seen[0].parents


def test_blob_pdf_upload_processes_pages_and_serves_pdf(client, stack, blob):
    pdf = make_pdf(["Graph neural networks pass messages between nodes. " * 6,
                    "The RoboNav dataset reports a success rate of 91.2 percent. " * 6])
    r = upload(client, "paper.pdf", pdf, stack["id"])
    did = r.json()["id"]
    doc = client.get(f"/api/documents/{did}").json()
    assert doc["status"] == "processed", doc.get("error")
    assert doc["page_count"] == 2
    f = client.get(f"/api/documents/{did}/file")
    assert f.status_code == 200 and f.content == pdf
    assert f.headers["content-type"] == "application/pdf"
    assert next(c for c in blob.calls if c[0] == "put")[3] == "application/pdf"


def test_blob_download_returns_bytes_with_safe_headers(client, stack, blob):
    did = upload(client, "paper.md", TEXT, stack["id"]).json()["id"]
    f = client.get(f"/api/documents/{did}/file")
    assert f.status_code == 200 and f.content == TEXT
    assert f.headers["content-type"].startswith("text/plain")
    assert f.headers["content-disposition"] == "inline"
    assert f.headers["x-content-type-options"] == "nosniff"
    assert any(c[0] == "get" and c[2] == "private" for c in blob.calls)


def test_blob_delete_removes_object_and_row(client, stack, blob):
    did = upload(client, "paper.md", TEXT, stack["id"]).json()["id"]
    key = storage.BLOB_PREFIX + _stored_name(did)
    assert key in blob.objects
    assert client.delete(f"/api/documents/{did}").status_code == 204
    assert key not in blob.objects
    assert client.get(f"/api/documents/{did}").status_code == 404


# ---- failure paths

def test_blob_download_missing_object_is_404(client, stack, blob):
    did = upload(client, "paper.md", TEXT, stack["id"]).json()["id"]
    blob.objects.clear()
    r = client.get(f"/api/documents/{did}/file")
    assert r.status_code == 404 and r.json()["detail"] == "The stored file is missing"


def test_blob_download_invalid_stored_name_is_404_and_never_calls_blob(client, stack, blob):
    did = upload(client, "paper.md", TEXT, stack["id"]).json()["id"]
    with SessionLocal() as db:
        db.get(m.Document, did).stored_name = "../../etc/passwd"
        db.commit()
    blob.calls.clear()
    assert client.get(f"/api/documents/{did}/file").status_code == 404
    assert blob.calls == []


SECRET = "vercel_blob_rw_SECRETTOKEN123 https://store.private.blob.vercel-storage.com/uploads/x C:\\internal\\path"


def test_blob_download_storage_error_is_502_with_safe_message(client, stack, blob, caplog):
    did = upload(client, "paper.md", TEXT, stack["id"]).json()["id"]
    blob.fail_on["get"] = RuntimeError(SECRET)
    r = client.get(f"/api/documents/{did}/file")
    assert r.status_code == 502
    assert r.json()["detail"] == "The file storage service is unavailable. Try again later."
    for leaked in ("SECRETTOKEN", "vercel", "internal", "RuntimeError", "uploads/"):
        assert leaked not in r.text
    assert "SECRETTOKEN" not in caplog.text  # logs carry the exception type only


def test_blob_missing_object_still_404_not_502(client, stack, blob):
    did = upload(client, "paper.md", TEXT, stack["id"]).json()["id"]
    blob.objects.clear()
    assert client.get(f"/api/documents/{did}/file").status_code == 404


def test_storage_read_error_type_and_chaining(blob):
    blob.fail_on["get"] = RuntimeError(SECRET)
    with pytest.raises(storage.StorageError) as ei:
        storage.read("a" * 32 + ".txt")
    assert "SECRET" not in str(ei.value)
    assert isinstance(ei.value.__cause__, RuntimeError)


def test_blob_processing_read_error_marks_document_failed_without_leaking(client, stack, blob):
    did = upload(client, "paper.md", TEXT, stack["id"]).json()["id"]
    with SessionLocal() as db:
        db.get(m.Document, did).status = "failed"
        db.commit()
    blob.fail_on["get"] = RuntimeError(SECRET)
    assert client.post(f"/api/documents/{did}/reprocess").status_code == 202
    doc = client.get(f"/api/documents/{did}").json()
    assert doc["status"] == "failed"
    assert "SECRETTOKEN" not in doc["error"] and "internal" not in doc["error"]


def test_blob_delete_when_object_already_gone_still_succeeds(client, stack, blob):
    did = upload(client, "paper.md", TEXT, stack["id"]).json()["id"]
    blob.objects.clear()
    assert client.delete(f"/api/documents/{did}").status_code == 204
    assert client.get(f"/api/documents/{did}").status_code == 404


def test_blob_delete_storage_error_is_logged_and_row_is_still_deleted(client, stack, blob):
    did = upload(client, "paper.md", TEXT, stack["id"]).json()["id"]
    blob.fail_on["delete"] = RuntimeError("blob service unavailable")
    assert client.delete(f"/api/documents/{did}").status_code == 204
    assert client.get(f"/api/documents/{did}").status_code == 404


def test_blob_upload_storage_error_is_502_and_creates_no_document(client, stack, blob, caplog):
    blob.fail_on["put"] = RuntimeError(SECRET)
    r = upload(client, "paper.md", TEXT, stack["id"])
    assert r.status_code == 502
    assert r.json()["detail"] == "The file storage service is unavailable. Try again later."
    for leaked in ("SECRETTOKEN", "vercel", "internal", "RuntimeError", "uploads/"):
        assert leaked not in r.text
    assert "SECRETTOKEN" not in caplog.text
    assert client.get("/api/documents").json()["total"] == 0


def test_blob_upload_validation_errors_unchanged_when_blob_is_down(client, stack, blob):
    blob.fail_on["put"] = RuntimeError(SECRET)
    r = upload(client, "notes.exe", b"MZ", stack["id"])
    assert r.status_code == 415  # rejected before storage is touched
    assert not any(c[0] == "put" for c in blob.calls)


def test_blob_processing_outage_marks_document_failed_with_safe_message(client, stack, blob, caplog):
    did = upload(client, "paper.md", TEXT, stack["id"]).json()["id"]
    with SessionLocal() as db:
        db.get(m.Document, did).status = "failed"
        db.commit()
    blob.fail_on["get"] = RuntimeError(SECRET)
    caplog.clear()
    assert client.post(f"/api/documents/{did}/reprocess").status_code == 202
    doc = client.get(f"/api/documents/{did}").json()
    assert doc["status"] == "failed"
    assert doc["error"] == "The file storage service is unavailable. Try again later."
    for leaked in ("SECRETTOKEN", "vercel", "internal", "uploads/"):
        assert leaked not in str(doc) and leaked not in caplog.text


def test_blob_reprocess_with_missing_object_marks_document_failed(client, stack, blob):
    did = upload(client, "paper.md", TEXT, stack["id"]).json()["id"]
    with SessionLocal() as db:
        db.get(m.Document, did).status = "failed"
        db.commit()
    blob.objects.clear()
    assert client.post(f"/api/documents/{did}/reprocess").status_code == 202
    doc = client.get(f"/api/documents/{did}").json()
    assert doc["status"] == "failed" and "stored file is missing" in doc["error"]


# ---- local backend is unchanged

def test_local_backend_never_touches_blob_sdk(client, stack, monkeypatch):
    import vercel.blob.sync as sdk

    def boom(*a, **k):
        raise AssertionError("blob SDK called while storage_backend=local")

    for fn in ("put_blob", "get_blob", "delete_blob"):
        monkeypatch.setattr(sdk, fn, boom)
    assert settings.storage_backend == "local"
    did = upload(client, "paper.md", TEXT, stack["id"]).json()["id"]
    name = _stored_name(did)
    assert (settings.upload_dir / name).read_bytes() == TEXT
    f = client.get(f"/api/documents/{did}/file")
    assert f.status_code == 200 and f.content == TEXT
    assert f.headers["x-content-type-options"] == "nosniff"
    assert client.delete(f"/api/documents/{did}").status_code == 204
    assert not (settings.upload_dir / name).exists()


def test_local_download_missing_file_is_404(client, stack):
    did = upload(client, "paper.md", TEXT, stack["id"]).json()["id"]
    (settings.upload_dir / _stored_name(did)).unlink()
    r = client.get(f"/api/documents/{did}/file")
    assert r.status_code == 404 and r.json()["detail"] == "The stored file is missing"
