import json

from app.services import llm


def ask(client, q, **kw):
    r = client.post("/api/assistant/ask", json={"question": q, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def test_unanswerable_question_says_so(client, loaded):
    m = ask(client, "What is the capital of France and how does blockchain consensus work?")["message"]
    assert m["answered"] is False and m["citations"] == []
    assert "could not find" in m["content"].lower()


def test_empty_knowledge_base(client):
    m = ask(client, "What are SLAM methods?")["message"]
    assert m["answered"] is False and "no knowledge" in m["content"].lower()


def test_answer_has_evidence_with_document_and_page(client, loaded):
    m = ask(client, "Which models were compared on the COCO dataset?")["message"]
    assert m["answered"] and m["mode"] == "extractive"
    cites = m["citations"]
    assert cites and all(c["quote"] for c in cites)
    pdf = [c for c in cites if c.get("document_name") == "object_detection_survey.pdf"]
    assert pdf and all(c["page"] in (1, 2) for c in pdf if c["kind"] == "passage")
    for n in {int(x) for x in __import__("re").findall(r"\[(\d+)\]", m["content"])}:
        assert 1 <= n <= len(cites)  # every [n] points at a returned source
    assert "no generated text" in m["content"]  # extractive mode is labelled honestly


def test_which_documents_discuss_topic(client, loaded):
    m = ask(client, "Which papers discuss object detection?")["message"]
    assert "object_detection_survey.pdf" in m["content"]


def test_relationship_question_uses_graph_and_passages(client, loaded):
    r = ask(client, "How are SLAM and path planning related?")
    assert r["intent"] == "relation"
    kinds = {c["kind"] for c in r["message"]["citations"]}
    text = r["message"]["content"].lower()
    assert "passage" in kinds or "relationship" in kinds
    assert "slam" in text and "path planning" in text


def test_overview_question_lists_concept_cards(client, loaded):
    r = ask(client, "What are the main concepts in my uploaded research papers?")
    assert r["intent"] == "overview"
    cites = r["message"]["citations"]
    assert any(c["kind"] == "card" and c["card_id"] for c in cites)
    cid = next(c["card_id"] for c in cites if c["kind"] == "card")
    assert client.get(f"/api/cards/{cid}").status_code == 200  # cited card can be opened


def test_compare_question(client, loaded):
    r = ask(client, "Compare A* and RRT*")
    assert r["message"]["answered"]
    assert "A*" in r["message"]["content"]


def test_conversation_is_persisted(client, loaded):
    r = ask(client, "What is loop closure?")
    cid = r["conversation_id"]
    r2 = ask(client, "What is a costmap?", conversation_id=cid)
    assert r2["conversation_id"] == cid
    msgs = client.get(f"/api/assistant/conversations/{cid}/messages").json()
    assert [m["role"] for m in msgs] == ["user", "assistant", "user", "assistant"]
    assert client.get("/api/assistant/conversations").json()["total"] == 1


def test_stack_scoping(client, loaded):
    other = client.post("/api/stacks", json={"name": "Empty"}).json()
    m = ask(client, "What is loop closure?", stack_id=other["id"])["message"]
    assert m["answered"] is False


def test_question_validation(client):
    assert client.post("/api/assistant/ask", json={"question": "x"}).status_code == 422


class FakeLLM:
    name = "llm:fake-model"

    def __init__(self, reply):
        self.reply, self.calls = reply, []

    def complete(self, system, user, json_mode=False):
        self.calls.append((system, user))
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply(user) if callable(self.reply) else self.reply


def test_llm_answer_is_labelled_and_citations_validated(client, loaded):
    llm.set_provider_override(FakeLLM("Loop closure corrects drift [1]. Also see [99]."))
    m = ask(client, "What is loop closure?")["message"]
    assert m["mode"] == "llm:fake-model"
    assert "[99]" not in m["content"] and "[1]" in m["content"]  # invalid citation stripped


def test_llm_prompt_only_contains_retrieved_sources(client, loaded):
    fake = FakeLLM("ok [1]")
    llm.set_provider_override(fake)
    ask(client, "What is loop closure?")
    system, user = fake.calls[0]
    assert "ONLY" in system and "Sources:" in user and "loop closure" in user.lower()


def test_llm_failure_falls_back_to_extractive(client, loaded):
    llm.set_provider_override(FakeLLM(llm.LLMError("boom")))
    m = ask(client, "What is loop closure?")["message"]
    assert m["mode"] == "extractive" and "LLM unavailable" in m["content"]


def test_llm_card_generation_discards_unverifiable_quotes(client, stack):
    doc = ("Sparse Coding Study\n\nSparse coding represents signals with few active units. "
           "The Olshausen method learns a dictionary from natural image patches. "
           "Sparse coding explains receptive fields in visual cortex.")
    reply = json.dumps({"summary": "A study of sparse coding.", "keywords": ["sparse coding"], "cards": [
        {"type": "concept", "title": "Sparse coding", "summary": "few active units",
         "content": "x", "keywords": ["sparse"], "quote": "Sparse coding represents signals with few active units."},
        {"type": "finding", "title": "Invented result", "summary": "made up", "content": "x", "keywords": [],
         "quote": "Sparse coding cures all diseases in 99% of patients."},
    ]})
    llm.set_provider_override(FakeLLM(reply))
    from tests.conftest import upload

    r = upload(client, "sparse.md", doc.encode(), stack["id"])
    d = client.get(f"/api/documents/{r.json()['id']}").json()
    assert d["status"] == "processed" and d["generated_by"] == "llm:fake-model"
    titles = [c["title"] for c in client.get(f"/api/cards?stack_id={stack['id']}").json()["items"]]
    assert "Sparse coding" in titles and "Invented result" not in titles
    act = client.get("/api/activity?kind=document").json()["items"]
    assert any("discarded" in " ".join(a["meta"].get("notes", [])) for a in act)


def test_llm_card_generation_failure_falls_back(client, stack):
    llm.set_provider_override(FakeLLM(llm.LLMError("down")))
    from tests.conftest import upload

    doc = "Title of Paper\n\n" + "Sparse coding represents signals with few active units. " * 6
    r = upload(client, "x.md", doc.encode(), stack["id"])
    d = client.get(f"/api/documents/{r.json()['id']}").json()
    assert d["status"] == "processed" and d["generated_by"] == "extractive"
