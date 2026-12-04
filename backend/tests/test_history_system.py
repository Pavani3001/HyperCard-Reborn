from sqlalchemy import create_engine, inspect

from app import models  # noqa: F401
from app.db import Base


def test_health_reports_honest_llm_mode(client):
    h = client.get("/api/health").json()
    assert h["status"] == "ok" and h["llm"]["mode"] == "extractive" and h["llm"]["llm_enabled"] is False


def test_dashboard_counts_and_recent_activity(client, loaded):
    d = client.get("/api/dashboard").json()
    assert d["stacks"] == 1 and d["documents"] == 4 and d["cards"] > 20
    assert d["documents_by_status"] == {"processed": 4}
    assert d["pending_reviews"] > 0
    kinds = {a["kind"] for a in d["recent_activity"]}
    assert kinds & {"document", "card"}


def test_activity_covers_card_lifecycle_and_documents(client, stack):
    c = client.post("/api/cards", json={"stack_id": stack["id"], "title": "T"}).json()
    client.patch(f"/api/cards/{c['id']}", json={"summary": "x"})
    client.delete(f"/api/cards/{c['id']}")
    events = [a["event"] for a in client.get("/api/activity?kind=card").json()["items"]]
    assert events == ["deleted", "updated", "created"]  # newest first
    assert all(a["created_at"].endswith("Z") for a in client.get("/api/activity").json()["items"])


def test_activity_pagination(client, stack):
    for i in range(5):
        client.post("/api/cards", json={"stack_id": stack["id"], "title": f"c{i}"})
    p = client.get("/api/activity?kind=card&limit=2&offset=2").json()
    assert p["total"] == 5 and len(p["items"]) == 2


def test_contradiction_candidates_need_review(client, loaded):
    cands = client.get(f"/api/conflicts?stack_id={loaded['stack_id']}").json()
    assert cands, "the sample notes disagree on A* vs RRT* planning time"
    top = cands[0]
    assert "needs human review" in top["status"] and top["reasons"]
    assert any("time" in r.lower() or "planning" in r.lower() for c in cands for r in c["reasons"])


def test_search_returns_cards_and_passages(client, loaded):
    r = client.get("/api/search?q=loop closure").json()
    assert r["cards"] and r["passages"]
    assert r["passages"][0]["document_name"].endswith(".md")
    assert client.get("/api/search?q=x").status_code == 422


def test_sample_load_is_idempotent(client, loaded):
    again = client.post("/api/sample/load").json()
    assert again["created"] is False
    assert client.get("/api/documents").json()["total"] == 4


def test_every_model_table_exists_in_migrated_database(client):
    from app.config import settings

    insp = inspect(create_engine(settings.effective_database_url))
    assert set(Base.metadata.tables) <= set(insp.get_table_names())
    assert "alembic_version" in insp.get_table_names()


def test_persistence_across_sessions(client, stack):
    client.post("/api/cards", json={"stack_id": stack["id"], "title": "Persisted"})
    from app.db import SessionLocal

    with SessionLocal() as db:  # a brand-new session sees committed data
        assert db.query(models.Card).filter_by(title="Persisted").count() == 1


def test_unknown_route_and_validation_shape(client):
    assert client.get("/api/cards/abc").status_code == 422
    assert client.get("/api/cards/424242").json()["detail"] == "Card #424242 not found"
