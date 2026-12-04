import os
import tempfile
import warnings

# Isolate all state in a temp dir BEFORE the app is imported.
_TMP = tempfile.mkdtemp(prefix="hcr_test_")
os.environ["DATA_DIR"] = _TMP
os.environ["LLM_PROVIDER"] = "none"
os.environ["LLM_API_KEY"] = ""
warnings.filterwarnings("ignore")

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import models  # noqa: E402
from app.db import Base, SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.services import llm  # noqa: E402


@pytest.fixture(scope="session")
def _client():
    with TestClient(app) as c:
        yield c


@pytest.fixture()
def client(_client):
    """Per-test clean database (schema comes from the real Alembic migration)."""
    yield _client
    llm.set_provider_override(None)
    with SessionLocal() as db:
        for table in reversed(Base.metadata.sorted_tables):
            if table.name not in ("action_definitions", "alembic_version"):
                db.execute(table.delete())
        db.add(models.Profile(id=1, name="Local workspace"))
        db.commit()


@pytest.fixture()
def stack(client):
    return client.post("/api/stacks", json={"name": "Test stack"}).json()


@pytest.fixture()
def loaded(client):
    """The bundled sample documents processed through the real pipeline."""
    r = client.post("/api/sample/load")
    assert r.status_code == 200 and r.json()["created"]
    return r.json()


def upload(client, name: str, data: bytes, stack_id: int | None = None):
    files = {"file": (name, data)}
    return client.post("/api/documents", files=files, data={"stack_id": stack_id} if stack_id else {})


def make_pdf(pages: list[str]) -> bytes:
    import pymupdf

    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        if text:
            page.insert_textbox(pymupdf.Rect(50, 50, 550, 780), text, fontsize=11)
    return doc.tobytes()
