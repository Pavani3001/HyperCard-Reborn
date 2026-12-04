import re

from app.services.extraction import ExtractionError, chunk_pages, extract_pages
from tests.conftest import make_pdf, upload

import pytest

PAPER = (
    "Graph Neural Networks for Molecules\n\n"
    "Graph neural networks (GNN) learn representations of molecules. A graph neural network passes messages along bonds. "
    "We show that the Message Passing algorithm achieves an accuracy of 91.5% on the QM9 dataset. "
    "The QM9 dataset contains small organic molecules. The Message Passing algorithm is slower than fingerprints. "
    "Graph neural networks are widely used for molecule property prediction.\n\n"
    "Molecule property prediction is a regression task. The QM9 dataset is a standard benchmark for molecule property prediction."
)


def test_pdf_extraction_keeps_page_numbers(tmp_path):
    p = tmp_path / "a.pdf"
    p.write_bytes(make_pdf(["First page about alpha waves in sleep research and measurement.",
                            "Second page about beta waves and attention measurements in subjects."]))
    pages = extract_pages(p, "pdf")
    assert [pg.number for pg in pages] == [1, 2]
    assert "alpha waves" in pages[0].text and "beta waves" in pages[1].text
    chunks = chunk_pages(pages)
    assert {c.page for c in chunks} == {1, 2}


def test_scanned_pdf_gives_clear_error(tmp_path):
    p = tmp_path / "scan.pdf"
    p.write_bytes(make_pdf(["", ""]))  # image-only/blank pages: no text layer
    with pytest.raises(ExtractionError, match="scanned"):
        extract_pages(p, "pdf")


def test_upload_markdown_generates_cards_with_verbatim_sources(client, stack):
    r = upload(client, "gnn.md", PAPER.encode(), stack["id"])
    assert r.status_code == 202
    doc = client.get(f"/api/documents/{r.json()['id']}").json()
    assert doc["status"] == "processed", doc
    assert doc["generated_by"] == "extractive"  # never presented as an LLM
    assert doc["summary"] and doc["keywords"]
    cards = client.get(f"/api/cards?stack_id={stack['id']}").json()
    assert cards["total"] >= 4
    types = {c["card_type"] for c in cards["items"]}
    assert "paper" in types and "finding" in types
    flat = re.sub(r"\s+", " ", PAPER)
    for c in cards["items"]:
        detail = client.get(f"/api/cards/{c['id']}").json()
        assert detail["sources"], f"card {c['title']} has no source"
        for s in detail["sources"]:
            assert s["document_name"] == "gnn.md"
            assert re.sub(r"\s+", " ", s["quote"]) in flat, "quote must be verbatim from the document"
        assert c["generated_by"] == "extractive"


def test_finding_card_has_structured_metrics(client, stack):
    upload(client, "gnn.md", PAPER.encode(), stack["id"])
    cards = client.get(f"/api/cards?stack_id={stack['id']}&card_type=finding").json()["items"]
    detail = [client.get(f"/api/cards/{c['id']}").json() for c in cards]
    values = [m["value"] for d in detail for m in d["data"].get("metrics", [])]
    assert 91.5 in values


def test_pdf_upload_records_page_references(client, stack):
    pdf = make_pdf(["Intro page. Robots use lidar sensors for mapping. Lidar sensors measure distance with lasers. "
                    "Lidar sensors are common in robots.",
                    "Second page. Lidar sensors produce point clouds. Point clouds are processed by mapping algorithms. "
                    "Point clouds describe the environment."])
    r = upload(client, "lidar.pdf", pdf, stack["id"])
    doc = client.get(f"/api/documents/{r.json()['id']}").json()
    assert doc["status"] == "processed" and doc["page_count"] == 2
    cards = client.get(f"/api/cards?stack_id={stack['id']}").json()["items"]
    pages = {s["page"] for c in cards for s in client.get(f"/api/cards/{c['id']}").json()["sources"]}
    assert pages <= {1, 2} and pages


def test_scanned_pdf_upload_marks_document_failed(client, stack):
    r = upload(client, "scan.pdf", make_pdf(["", ""]), stack["id"])
    assert r.status_code == 202
    doc = client.get(f"/api/documents/{r.json()['id']}").json()
    assert doc["status"] == "failed" and "scanned" in doc["error"].lower()
    assert client.get(f"/api/cards?stack_id={stack['id']}").json()["total"] == 0


@pytest.mark.parametrize("name,data,status,fragment", [
    ("malware.exe", b"MZ....", 415, "Unsupported file type"),
    ("fake.pdf", b"this is not a pdf" * 10, 415, "does not match"),
    ("empty.txt", b"", 400, "empty"),
    ("bin.txt", b"\x00\x01\x02" * 100, 415, "does not match"),
])
def test_invalid_uploads_rejected(client, stack, name, data, status, fragment):
    r = upload(client, name, data, stack["id"])
    assert r.status_code == status and fragment in r.json()["detail"]


def test_upload_size_limit(client, stack, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "max_upload_mb", 1)
    r = upload(client, "big.txt", b"a " * (1024 * 1024), stack["id"])
    assert r.status_code == 413


def test_too_short_text_fails_gracefully(client, stack):
    r = upload(client, "tiny.txt", b"hello world", stack["id"])
    doc = client.get(f"/api/documents/{r.json()['id']}").json()
    assert doc["status"] == "failed" and "too little text" in doc["error"]


def test_path_traversal_filename_is_sanitised(client, stack):
    r = upload(client, "../../evil.md", PAPER.encode(), stack["id"])
    assert r.status_code == 202 and r.json()["filename"] == "evil.md"


def test_same_knowledge_from_two_documents_merges_cards(client, stack):
    upload(client, "a.md", PAPER.encode(), stack["id"])
    n1 = client.get(f"/api/cards?stack_id={stack['id']}").json()["total"]
    upload(client, "b.md", PAPER.encode(), stack["id"])
    cards = client.get(f"/api/cards?stack_id={stack['id']}&card_type=concept").json()["items"]
    docs = {s["document_name"] for c in cards for s in client.get(f"/api/cards/{c['id']}").json()["sources"]}
    assert docs == {"a.md", "b.md"}  # provenance from both documents
    assert client.get(f"/api/cards?stack_id={stack['id']}").json()["total"] < n1 * 2  # not duplicated


def test_document_listing_chunks_and_delete_keeps_cards(client, stack):
    r = upload(client, "gnn.md", PAPER.encode(), stack["id"])
    did = r.json()["id"]
    assert client.get(f"/api/documents/{did}/chunks").json()["total"] >= 1
    assert client.get(f"/api/documents/{did}/file").status_code == 200
    assert client.get(f"/api/documents/{did}/cards").json()
    assert client.delete(f"/api/documents/{did}").status_code == 204
    assert client.get(f"/api/documents/{did}").status_code == 404
    cards = client.get(f"/api/cards?stack_id={stack['id']}").json()["items"]
    assert cards
    src = client.get(f"/api/cards/{cards[0]['id']}").json()["sources"][0]
    assert src["document_name"] == "gnn.md" and src["document_id"] is None  # provenance survives


# ---- AI relationships always start as "suggested" (regression for the structural-edge bug)
STRUCTURAL_LABELS = {"describes", "uses dataset", "reports", "asks about"}


def _all_edges(client, stack_id: int) -> list[dict]:
    return client.get(f"/api/relationships?stack_id={stack_id}&limit=500").json()["items"]


def test_structural_ai_relationships_start_as_suggested(client, loaded):
    edges = _all_edges(client, loaded["stack_id"])
    ai = [e for e in edges if e["origin"] == "ai"]
    assert ai, "the sample stack should generate AI relationships"
    # the four structural kinds must actually occur, otherwise this test would pass trivially
    structural = {e["label"] for e in ai if e["label"] in STRUCTURAL_LABELS}
    assert structural == STRUCTURAL_LABELS, f"structural labels generated: {structural}"
    assert {e["status"] for e in ai} == {"suggested"}, [(e["label"], e["status"]) for e in ai if e["status"] != "suggested"]
    # nothing is approved until a human does it
    assert client.get(f"/api/relationships?stack_id={loaded['stack_id']}&status=approved").json()["total"] == 0


def test_every_ai_relationship_has_evidence(client, loaded, stack):
    upload(client, "gnn.md", PAPER.encode(), stack["id"])
    for sid in (loaded["stack_id"], stack["id"]):
        ai = [e for e in _all_edges(client, sid) if e["origin"] == "ai"]
        assert ai
        for e in ai:
            assert e["evidence"].strip(), f"AI edge {e['id']} ({e['label']}) has no evidence"
            assert e["status"] == "suggested"


def test_create_relationship_forces_suggested_for_ai(client, stack):
    from app.db import SessionLocal
    from app.services import relations

    a = client.post("/api/cards", json={"stack_id": stack["id"], "title": "A", "card_type": "note"}).json()
    b = client.post("/api/cards", json={"stack_id": stack["id"], "title": "B", "card_type": "note"}).json()
    with SessionLocal() as db:
        rel = relations.create_relationship(db, source=a["id"], target=b["id"], label="describes", origin="ai",
                                            status="approved", evidence="quote", confidence=0.9)
        assert rel is not None
        assert rel.status == "suggested" and rel.origin == "ai"
        db.rollback()


def test_manual_relationships_remain_approved(client, stack):
    a = client.post("/api/cards", json={"stack_id": stack["id"], "title": "A", "card_type": "note"}).json()
    b = client.post("/api/cards", json={"stack_id": stack["id"], "title": "B", "card_type": "note"}).json()
    r = client.post("/api/relationships", json={"source_card_id": a["id"], "target_card_id": b["id"], "label": "uses"})
    assert r.status_code == 201
    assert r.json()["origin"] == "manual" and r.json()["status"] == "approved"
    # a human can still approve and reject suggestions explicitly
    assert client.patch(f"/api/relationships/{r.json()['id']}", json={"status": "suggested"}).json()["status"] == "suggested"
    assert client.patch(f"/api/relationships/{r.json()['id']}", json={"status": "approved"}).json()["status"] == "approved"
