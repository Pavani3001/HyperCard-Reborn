import time

import pytest

from app.config import settings
from app.services import actions as svc


def mk(client, stack_id, title, **kw):
    return client.post("/api/cards", json={"stack_id": stack_id, "title": title, **kw}).json()


def metric(name, value, unit=""):
    return {"name": name, "value": value, "unit": unit, "context": "t"}


@pytest.fixture()
def two_cards(client, stack):
    a = mk(client, stack["id"], "Alpha", card_type="algorithm", summary="Alpha is fast.", keywords=["speed", "grid"],
           data={"metrics": [metric("accuracy", 90, "%"), metric("latency", 10, "ms")]})
    b = mk(client, stack["id"], "Beta", card_type="algorithm", summary="Beta is accurate.", keywords=["accuracy", "grid"],
           data={"metrics": [metric("accuracy", 80, "%"), metric("latency", 30, "ms")]})
    return a, b


def request(client, key, ids, params=None):
    return client.post("/api/actions/executions", json={"action_key": key, "card_ids": ids, "params": params or {}})


def test_action_catalogue(client):
    keys = {a["key"] for a in client.get("/api/actions").json()}
    assert keys == {"compare_cards", "calculate_metrics", "summarize_connected", "python_experiment_template", "export_report"}


def test_nothing_runs_without_approval(client, two_cards):
    r = request(client, "compare_cards", [c["id"] for c in two_cards])
    assert r.status_code == 201
    ex = r.json()
    assert ex["status"] == "pending_approval" and ex["result"] is None and ex["approved_at"] is None
    assert client.get(f"/api/actions/executions/{ex['id']}").json()["status"] == "pending_approval"


def test_calculate_metrics_end_to_end(client, two_cards):
    ids = [c["id"] for c in two_cards]
    ex = request(client, "calculate_metrics", ids, {"metric": "accuracy"}).json()
    done = client.post(f"/api/actions/executions/{ex['id']}/approve").json()
    assert done["status"] == "succeeded" and done["approved_at"] and done["duration_ms"] is not None
    stats = done["result"]["data"]["stats"]["accuracy [%]"]
    assert stats["mean"] == 85 and stats["min"] == 80 and stats["max"] == 90 and stats["n"] == 2
    assert "latency" not in done["result"]["output"]  # filter applied


def test_compare_cards_output(client, two_cards):
    ex = request(client, "compare_cards", [c["id"] for c in two_cards]).json()
    out = client.post(f"/api/actions/executions/{ex['id']}/approve").json()["result"]
    assert "Alpha" in out["output"] and "Beta" in out["output"]
    assert out["data"]["shared_keywords"] == ["grid"]
    assert "accuracy" in out["data"]["comparable_metrics"]


def test_experiment_template_is_text_only_and_valid_python(client, two_cards):
    ex = request(client, "python_experiment_template", [c["id"] for c in two_cards], {"runs": 3, "seed": 7}).json()
    res = client.post(f"/api/actions/executions/{ex['id']}/approve").json()["result"]
    code = res["output"]
    assert res["data"]["executed"] is False and "RUNS = 3" in code and "SEED = 7" in code
    compile(code, "template.py", "exec")  # syntactically valid; we deliberately do NOT run it
    assert client.get(f"/api/actions/executions/{ex['id']}/download").text == code


def test_template_title_injection_is_neutralised(client, stack):
    evil = mk(client, stack["id"], "x'); import os; os.system('echo pwned') #", summary="s")
    ex = request(client, "python_experiment_template", [evil["id"]]).json()
    code = client.post(f"/api/actions/executions/{ex['id']}/approve").json()["result"]["output"]
    compile(code, "t.py", "exec")
    for line in code.splitlines():
        assert not line.strip().startswith("import os")  # payload never becomes a statement


def test_summarize_connected_and_export(client, two_cards):
    a, b = two_cards
    client.post("/api/relationships", json={"source_card_id": a["id"], "target_card_id": b["id"], "label": "compared with",
                                            "evidence": "Alpha vs Beta"})
    ex = request(client, "summarize_connected", [a["id"]]).json()
    out = client.post(f"/api/actions/executions/{ex['id']}/approve").json()["result"]["output"]
    assert "Beta" in out and "compared with" in out and "Alpha vs Beta" in out
    ex = request(client, "export_report", [a["id"], b["id"]], {"title": "My report"}).json()
    rep = client.post(f"/api/actions/executions/{ex['id']}/approve").json()["result"]["output"]
    assert rep.startswith("# My report") and "Alpha \u2014compared with\u2192 Beta" in rep


def test_input_validation(client, two_cards):
    ids = [c["id"] for c in two_cards]
    assert request(client, "nope", ids).status_code == 404
    assert request(client, "compare_cards", ids[:1]).status_code == 422  # needs 2 cards
    assert request(client, "compare_cards", [999999, ids[0]]).status_code == 422
    assert request(client, "python_experiment_template", ids, {"runs": 10_000}).status_code == 422
    assert request(client, "python_experiment_template", ids, {"runs": "5"}).status_code == 422
    assert request(client, "compare_cards", ids, {"shell": "rm -rf /"}).status_code == 422  # unknown params rejected
    assert client.post("/api/actions/executions", json={"action_key": "compare_cards", "card_ids": []}).status_code == 422


def test_failure_is_recorded_not_raised(client, stack):
    c = mk(client, stack["id"], "No numbers", summary="text only")
    ex = request(client, "calculate_metrics", [c["id"]]).json()
    done = client.post(f"/api/actions/executions/{ex['id']}/approve")
    assert done.status_code == 200 and done.json()["status"] == "failed"
    assert "structured metrics" in done.json()["error"].lower()


def test_reject_and_state_machine(client, two_cards):
    ids = [c["id"] for c in two_cards]
    ex = request(client, "compare_cards", ids).json()
    assert client.post(f"/api/actions/executions/{ex['id']}/reject").json()["status"] == "rejected"
    assert client.post(f"/api/actions/executions/{ex['id']}/approve").status_code == 409  # cannot run after reject
    ex2 = request(client, "compare_cards", ids).json()
    client.post(f"/api/actions/executions/{ex2['id']}/approve")
    assert client.post(f"/api/actions/executions/{ex2['id']}/approve").status_code == 409  # no double run
    assert client.get(f"/api/actions/executions/{ex['id']}/download").status_code == 409


def test_timeout_is_enforced(client, two_cards, monkeypatch):
    def slow(cards, params):
        time.sleep(1.0)
        return {"title": "x", "format": "markdown", "output": "x", "data": {}}

    spec = svc.ActionSpec("slow", "Slow", "slow", 1, 5, slow)
    monkeypatch.setitem(svc.ACTIONS, "slow", spec)
    monkeypatch.setattr(settings, "action_timeout_s", 0.2)
    ex = request(client, "slow", [two_cards[0]["id"]]).json()
    done = client.post(f"/api/actions/executions/{ex['id']}/approve").json()
    assert done["status"] == "failed" and "Timed out" in done["error"]


def test_unexpected_crash_is_contained(client, two_cards, monkeypatch):
    def boom(cards, params):
        raise RuntimeError("secret-internal-detail")

    monkeypatch.setitem(svc.ACTIONS, "boom", svc.ActionSpec("boom", "Boom", "b", 1, 5, boom))
    ex = request(client, "boom", [two_cards[0]["id"]]).json()
    done = client.post(f"/api/actions/executions/{ex['id']}/approve").json()
    assert done["status"] == "failed" and "secret-internal-detail" not in done["error"]


def test_actions_receive_no_secrets(client, two_cards, monkeypatch):
    seen = {}

    def spy(cards, params):
        seen["cards"], seen["params"] = cards, params
        return {"title": "x", "format": "markdown", "output": "ok", "data": {}}

    monkeypatch.setattr(settings, "llm_api_key", "sk-super-secret")
    monkeypatch.setitem(svc.ACTIONS, "spy", svc.ActionSpec("spy", "Spy", "s", 1, 5, spy))
    ex = request(client, "spy", [two_cards[0]["id"]]).json()
    client.post(f"/api/actions/executions/{ex['id']}/approve")
    assert "sk-super-secret" not in repr(seen)


def test_execution_history_and_activity(client, two_cards):
    ids = [c["id"] for c in two_cards]
    for _ in range(2):
        ex = request(client, "compare_cards", ids).json()
        client.post(f"/api/actions/executions/{ex['id']}/approve")
    hist = client.get("/api/actions/executions?status=succeeded").json()
    assert hist["total"] == 2 and hist["items"][0]["action_name"] == "Compare cards"
    events = [a["event"] for a in client.get("/api/activity?kind=action").json()["items"]]
    assert {"requested", "approved", "succeeded"} <= set(events)

