"""End-to-end demo flow against a RUNNING backend (default http://localhost:8000).

Follows the 10-step hackathon demo using real HTTP calls and the real pipeline:
  upload a PDF -> extraction -> cards -> graph -> assistant -> action -> history.
Exit code 0 only if every step passes. Usage:  python scripts/e2e_demo.py [base_url] [pdf_path]
"""
import sys
import time
from pathlib import Path

import httpx

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000").rstrip("/") + "/api"
PDF = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).resolve().parent.parent / "samples" / "object_detection_survey.pdf"
c = httpx.Client(base_url=BASE, timeout=60)
failures: list[str] = []


def step(n: int, name: str, ok: bool, detail: str = ""):
    print(f"[{'PASS' if ok else 'FAIL'}] step {n}: {name}" + (f" - {detail}" if detail else ""))
    if not ok:
        failures.append(name)


health = c.get("/health").json()
step(1, "open app / API healthy", health["status"] == "ok", f"llm mode = {health['llm']['mode']}")

stack = c.post("/stacks", json={"name": f"E2E demo {int(time.time())}"}).json()
r = c.post("/documents", files={"file": (PDF.name, PDF.read_bytes())}, data={"stack_id": stack["id"]})
step(2, "upload research paper (PDF)", r.status_code == 202, f"document #{r.json().get('id')}")
doc_id = r.json()["id"]

for _ in range(60):
    doc = c.get(f"/documents/{doc_id}").json()
    if doc["status"] in ("processed", "failed"):
        break
    time.sleep(0.5)
step(3, "AI extracts knowledge", doc["status"] == "processed" and bool(doc["summary"]),
     f"{doc['page_count']} pages, {len(doc['keywords'])} keywords, summary by {doc['generated_by']}")

cards = c.get(f"/cards?stack_id={stack['id']}&limit=200").json()
sourced = [x for x in cards["items"] if x["source_count"] > 0]
step(4, "intelligent cards generated with sources", cards["total"] >= 8 and len(sourced) == cards["total"],
     f"{cards['total']} cards, types: {sorted({x['card_type'] for x in cards['items']})}")
first = c.get(f"/cards/{cards['items'][0]['id']}").json()
pages = {s["page"] for x in cards["items"] for s in c.get(f"/cards/{x['id']}").json()["sources"]}
step(5, "view cards with page references", pages <= {1, 2} and pages, f"source pages: {sorted(p for p in pages if p)}")

g = c.get(f"/graph?stack_id={stack['id']}").json()
step(6, "knowledge graph has nodes and evidence-backed edges", len(g["nodes"]) == cards["total"] and len(g["edges"]) > 0
     and all(e["evidence"] for e in g["edges"]), f"{len(g['nodes'])} nodes, {len(g['edges'])} edges")

ans = c.post("/assistant/ask", json={"question": "How does YOLO compare with Faster R-CNN on COCO?", "stack_id": stack["id"]}).json()["message"]
step(7, "assistant answers from uploaded knowledge", ans["answered"] and len(ans["citations"]) > 0, f"mode={ans['mode']}")
step(8, "answer carries evidence (document + page)", any(x.get("document_name") == PDF.name and x.get("page") for x in ans["citations"]),
     "; ".join(f"[{x['n']}] {x.get('document_name')} p.{x.get('page')}" for x in ans["citations"][:4]))
none = c.post("/assistant/ask", json={"question": "Explain quantum chromodynamics lattice gauge theory", "stack_id": stack["id"]}).json()["message"]
step(8, "assistant refuses when nothing relevant exists", not none["answered"])

finds = [x["id"] for x in cards["items"] if x["card_type"] == "finding"]
ex = c.post("/actions/executions", json={"action_key": "calculate_metrics", "card_ids": finds, "params": {}}).json()
step(9, "action requested but NOT yet executed", ex["status"] == "pending_approval" and ex["result"] is None)
done = c.post(f"/actions/executions/{ex['id']}/approve").json()
step(9, "approved action executes", done["status"] == "succeeded", (done.get("error") or done["result"]["title"]))
hist = c.get("/actions/executions?limit=5").json()
step(10, "execution result + history recorded", any(h["id"] == ex["id"] and h["status"] == "succeeded" for h in hist["items"]))
if done["status"] == "succeeded":
    print("\n--- action output ---\n" + done["result"]["output"][:900])

print("\nRESULT:", "ALL PASSED" if not failures else f"FAILED: {failures}")
sys.exit(1 if failures else 0)
