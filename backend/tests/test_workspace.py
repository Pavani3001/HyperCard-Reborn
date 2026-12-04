def mk(client, stack_id, title="Card", **kw):
    r = client.post("/api/cards", json={"stack_id": stack_id, "title": title, **kw})
    assert r.status_code == 201, r.text
    return r.json()


def test_stack_crud(client):
    s = client.post("/api/stacks", json={"name": "  Research  ", "description": "d", "color": "#112233"})
    assert s.status_code == 201 and s.json()["name"] == "Research"
    sid = s.json()["id"]
    assert client.patch(f"/api/stacks/{sid}", json={"name": "Renamed"}).json()["name"] == "Renamed"
    assert client.get("/api/stacks").json()["total"] == 1
    assert client.delete(f"/api/stacks/{sid}").status_code == 204
    assert client.get(f"/api/stacks/{sid}").status_code == 404


def test_stack_validation(client):
    assert client.post("/api/stacks", json={"name": "   "}).status_code == 422
    r = client.post("/api/stacks", json={"name": "x", "color": "red"})
    assert r.status_code == 422 and isinstance(r.json()["detail"], str)


def test_delete_stack_removes_cards_and_edges(client, stack):
    a, b = mk(client, stack["id"], "A"), mk(client, stack["id"], "B")
    client.post("/api/relationships", json={"source_card_id": a["id"], "target_card_id": b["id"]})
    assert client.delete(f"/api/stacks/{stack['id']}").status_code == 204
    assert client.get("/api/cards").json()["total"] == 0
    assert client.get("/api/relationships").json()["total"] == 0


def test_card_crud_and_validation(client, stack):
    c = mk(client, stack["id"], "Kalman filter", card_type="algorithm", summary="s", content="body", keywords=["kalman", "Kalman"])
    assert c["keywords"] == ["kalman"]  # case-insensitive dedupe
    assert c["version"] == 1 and c["generated_by"] == "manual"
    upd = client.patch(f"/api/cards/{c['id']}", json={"title": "Kalman Filter", "summary": "new"})
    assert upd.json()["title"] == "Kalman Filter" and upd.json()["version"] == 2
    assert client.delete(f"/api/cards/{c['id']}").status_code == 204
    assert client.get(f"/api/cards/{c['id']}").status_code == 404
    assert client.post("/api/cards", json={"stack_id": stack["id"], "title": ""}).status_code == 422
    assert client.post("/api/cards", json={"stack_id": 9999, "title": "x"}).status_code == 404
    assert client.post("/api/cards", json={"stack_id": stack["id"], "title": "x", "card_type": "bogus"}).status_code == 422


def test_noop_edit_does_not_create_version(client, stack):
    c = mk(client, stack["id"], "Same")
    r = client.patch(f"/api/cards/{c['id']}", json={"title": "Same"})
    assert r.json()["version"] == 1


def test_versions_history_and_restore(client, stack):
    c = mk(client, stack["id"], "Original", summary="v1")
    client.patch(f"/api/cards/{c['id']}", json={"summary": "v2"})
    client.patch(f"/api/cards/{c['id']}", json={"summary": "v3"})
    versions = client.get(f"/api/cards/{c['id']}/versions").json()
    assert [v["version"] for v in versions] == [3, 2, 1]
    assert versions[-1]["snapshot"]["summary"] == "v1"
    restored = client.post(f"/api/cards/{c['id']}/restore/1").json()
    assert restored["summary"] == "v1" and restored["version"] == 4
    assert client.post(f"/api/cards/{c['id']}/restore/99").status_code == 404


def test_duplicate_card(client, stack):
    c = mk(client, stack["id"], "Orig", content="body", keywords=["k"])
    d = client.post(f"/api/cards/{c['id']}/duplicate").json()
    assert d["id"] != c["id"] and d["title"] == "Orig (copy)" and d["content"] == "body"


def test_navigation_search_filter_pagination(client, stack):
    ids = [mk(client, stack["id"], f"Card {i}", card_type="concept" if i % 2 else "finding",
              keywords=["even" if i % 2 == 0 else "odd"], content="needle" if i == 3 else "")["id"] for i in range(5)]
    mid = client.get(f"/api/cards/{ids[2]}").json()
    assert (mid["prev_id"], mid["next_id"], mid["position_in_stack"], mid["stack_size"]) == (ids[1], ids[3], 3, 5)
    assert client.get(f"/api/cards/{ids[0]}").json()["prev_id"] is None
    assert [c["id"] for c in client.get("/api/cards?q=needle").json()["items"]] == [ids[3]]
    assert client.get("/api/cards?card_type=finding").json()["total"] == 3
    assert client.get("/api/cards?tag=odd").json()["total"] == 2
    page = client.get("/api/cards?limit=2&offset=4").json()
    assert page["total"] == 5 and len(page["items"]) == 1


def test_relationship_rules(client, stack):
    a, b, c = (mk(client, stack["id"], t) for t in "ABC")
    r = client.post("/api/relationships", json={"source_card_id": a["id"], "target_card_id": b["id"], "label": "uses"})
    assert r.status_code == 201 and r.json()["status"] == "approved" and r.json()["origin"] == "manual"
    assert client.post("/api/relationships", json={"source_card_id": b["id"], "target_card_id": a["id"]}).status_code == 409
    assert client.post("/api/relationships", json={"source_card_id": a["id"], "target_card_id": a["id"]}).status_code == 422
    assert client.post("/api/relationships", json={"source_card_id": a["id"], "target_card_id": 999}).status_code == 404
    rid = r.json()["id"]
    assert client.patch(f"/api/relationships/{rid}", json={"label": "extends"}).json()["label"] == "extends"
    detail = client.get(f"/api/cards/{a['id']}").json()
    assert [x["target_title"] for x in detail["relationships"]] == ["B"]
    assert client.delete(f"/api/relationships/{rid}").status_code == 204
    assert client.get(f"/api/cards/{a['id']}").json()["relationships"] == []
    # after removal the pair can be linked again
    assert client.post("/api/relationships", json={"source_card_id": a["id"], "target_card_id": c["id"]}).status_code == 201


def test_graph_data_and_filters(client, stack):
    a = mk(client, stack["id"], "A", card_type="concept")
    b = mk(client, stack["id"], "B", card_type="algorithm")
    c = mk(client, stack["id"], "C", card_type="concept")
    client.post("/api/relationships", json={"source_card_id": a["id"], "target_card_id": b["id"], "label": "uses"})
    e2 = client.post("/api/relationships", json={"source_card_id": b["id"], "target_card_id": c["id"]}).json()
    client.patch(f"/api/relationships/{e2['id']}", json={"status": "suggested"})
    g = client.get(f"/api/graph?stack_id={stack['id']}").json()
    assert len(g["nodes"]) == 3 and len(g["edges"]) == 2
    assert {e["label"] for e in g["edges"]} >= {"uses"}
    assert len(client.get(f"/api/graph?stack_id={stack['id']}&include_suggested=false").json()["edges"]) == 1
    only = client.get(f"/api/graph?stack_id={stack['id']}&types=concept").json()
    assert {n["card_type"] for n in only["nodes"]} == {"concept"} and only["edges"] == []
    client.patch(f"/api/relationships/{e2['id']}", json={"status": "rejected"})
    assert len(client.get(f"/api/graph?stack_id={stack['id']}").json()["edges"]) == 1


def test_approve_reject_and_bulk_approve(client, loaded):
    sid = loaded["stack_id"]
    sug = client.get(f"/api/relationships?stack_id={sid}&status=suggested&limit=500").json()
    assert sug["total"] > 0
    first = sug["items"][0]
    assert first["evidence"], "AI suggestions must carry evidence"
    assert client.patch(f"/api/relationships/{first['id']}", json={"status": "rejected"}).json()["status"] == "rejected"
    n = client.post(f"/api/relationships/approve-all?stack_id={sid}").json()["approved"]
    assert n == sug["total"] - 1
    assert client.get(f"/api/relationships?stack_id={sid}&status=suggested").json()["total"] == 0
