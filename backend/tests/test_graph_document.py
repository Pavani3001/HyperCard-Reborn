"""Direct tests for GET /api/graph?document_id=... (temp DB from conftest; real migrations)."""
from app import models as m
from app.db import SessionLocal


def _doc(db, stack_id, name):
    d = m.Document(stack_id=stack_id, filename=name, stored_name=name + ".stored", file_type="txt",
                   size_bytes=1, sha256="0" * 64, status="processed")
    db.add(d)
    db.flush()
    return d


def _card(db, stack_id, title, document_id=None, card_type="concept"):
    c = m.Card(stack_id=stack_id, title=title, card_type=card_type, document_id=document_id)
    db.add(c)
    db.flush()
    return c


def _rel(db, a, b, status, label="related to"):
    r = m.Relationship(source_card_id=a.id, target_card_id=b.id, status=status, label=label,
                       origin="ai" if status == "suggested" else "manual")
    db.add(r)
    db.flush()
    return r


def seed(stack_id):
    """doc A owns a1,a2,a3; doc B owns b1 and b_cited (which also cites doc A); u is unrelated."""
    with SessionLocal() as db:
        A, B = _doc(db, stack_id, "a.txt"), _doc(db, stack_id, "b.txt")
        empty = _doc(db, stack_id, "empty.txt")
        a1 = _card(db, stack_id, "A1", A.id)
        a2 = _card(db, stack_id, "A2", A.id, "algorithm")
        a3 = _card(db, stack_id, "A3", A.id)
        b1 = _card(db, stack_id, "B1", B.id)
        bc = _card(db, stack_id, "B cited by A", B.id)
        u = _card(db, stack_id, "Unrelated", None)
        db.add(m.SourceReference(card_id=bc.id, document_id=A.id, document_name="a.txt", page=1, quote="q"))
        db.add(m.SourceReference(card_id=b1.id, document_id=B.id, document_name="b.txt", page=1, quote="q"))
        r_app = _rel(db, a1, a2, "approved")
        r_sug = _rel(db, a1, bc, "suggested")      # a1 (A) -> bc (cited by A): both included
        r_rej = _rel(db, a2, a3, "rejected")       # rejected: never returned
        _rel(db, a1, b1, "approved")               # b1 not in A: excluded
        _rel(db, a1, u, "suggested")               # unrelated: excluded
        db.commit()
        return {"A": A.id, "B": B.id, "empty": empty.id, "a1": a1.id, "a2": a2.id, "a3": a3.id, "b1": b1.id,
                "bc": bc.id, "u": u.id, "r_app": r_app.id, "r_sug": r_sug.id, "r_rej": r_rej.id}


def test_document_graph_nodes_and_edges(client, stack):
    ids = seed(stack["id"])
    r = client.get(f"/api/graph?document_id={ids['A']}")
    assert r.status_code == 200
    body = r.json()
    node_ids = {n["id"] for n in body["nodes"]}
    # 2 owned + 1 owned-by-other-but-cited; B-only and unrelated are excluded
    assert node_ids == {ids["a1"], ids["a2"], ids["a3"], ids["bc"]}
    assert ids["b1"] not in node_ids and ids["u"] not in node_ids
    edges = {e["id"]: e for e in body["edges"]}
    assert set(edges) == {ids["r_app"], ids["r_sug"]}  # both endpoints inside; rejected excluded
    assert edges[ids["r_app"]]["status"] == "approved"
    assert edges[ids["r_sug"]]["status"] == "suggested"
    assert ids["r_rej"] not in edges
    assert all(e["source"] in node_ids and e["target"] in node_ids for e in body["edges"])
    assert body["document"]["id"] == ids["A"] and body["document"]["filename"] == "a.txt"


def test_document_graph_cited_card_included_for_citing_document_only(client, stack):
    ids = seed(stack["id"])
    body = client.get(f"/api/graph?document_id={ids['B']}").json()
    assert {n["id"] for n in body["nodes"]} == {ids["b1"], ids["bc"]}
    assert body["edges"] == []  # a1->b1 and a1->bc have a1 outside B's graph


def test_document_graph_unknown_document_404(client, stack):
    seed(stack["id"])
    r = client.get("/api/graph?document_id=99999")
    assert r.status_code == 404 and isinstance(r.json()["detail"], str)


def test_document_graph_empty_document(client, stack):
    ids = seed(stack["id"])
    r = client.get(f"/api/graph?document_id={ids['empty']}")
    assert r.status_code == 200
    body = r.json()
    assert body["nodes"] == [] and body["edges"] == []
    assert body["document"]["id"] == ids["empty"]


def test_document_graph_include_suggested_false(client, stack):
    ids = seed(stack["id"])
    body = client.get(f"/api/graph?document_id={ids['A']}&include_suggested=false").json()
    assert {e["id"] for e in body["edges"]} == {ids["r_app"]}


def test_document_graph_types_filter(client, stack):
    ids = seed(stack["id"])
    body = client.get(f"/api/graph?document_id={ids['A']}&types=algorithm").json()
    assert {n["id"] for n in body["nodes"]} == {ids["a2"]}
    assert body["edges"] == []


def test_graph_without_document_id_unchanged(client, stack):
    ids = seed(stack["id"])
    body = client.get("/api/graph").json()
    assert {n["id"] for n in body["nodes"]} == {ids[k] for k in ("a1", "a2", "a3", "b1", "bc", "u")}
    assert "document" not in body
    assert {e["status"] for e in body["edges"]} == {"approved", "suggested"}  # rejected never returned
    assert ids["r_rej"] not in {e["id"] for e in body["edges"]}


def test_graph_stack_types_and_suggested_filters_still_work(client, stack):
    ids = seed(stack["id"])
    other = client.post("/api/stacks", json={"name": "Other"}).json()
    with SessionLocal() as db:
        o1, o2 = _card(db, other["id"], "O1"), _card(db, other["id"], "O2", card_type="paper")
        _rel(db, o1, o2, "approved")
        db.commit()
    s = client.get(f"/api/graph?stack_id={other['id']}").json()
    assert {n["title"] for n in s["nodes"]} == {"O1", "O2"} and len(s["edges"]) == 1
    t = client.get(f"/api/graph?stack_id={stack['id']}&types=algorithm").json()
    assert {n["id"] for n in t["nodes"]} == {ids["a2"]} and t["edges"] == []
    approved_only = client.get(f"/api/graph?stack_id={stack['id']}&include_suggested=false").json()
    assert {e["status"] for e in approved_only["edges"]} == {"approved"}
    # stack_id and document_id combine
    both = client.get(f"/api/graph?stack_id={other['id']}&document_id={ids['A']}").json()
    assert both["nodes"] == []
