"""Possible-contradiction candidates between cards from different documents.

This is a heuristic filter to focus human review. It does NOT decide who is right and never edits cards.
A pair is flagged when the claims are about the same thing (high token overlap) and either
  * they report different numbers for the same metric name, or
  * one asserts and the other negates (not / no / never / fails / cannot ...).
"""
import re
from itertools import combinations

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import models as m
from .nlp import content_tokens, jaccard

_NEG = re.compile(r"\b(not|no|never|cannot|can't|fails?|failed|unable|without|neither|nor|worse|lower|slower)\b", re.I)
_POS = re.compile(r"\b(better|higher|faster|outperform\w*|improv\w+|superior|achiev\w+)\b", re.I)


def find_candidates(db: Session, stack_id: int | None = None, limit: int = 20) -> list[dict]:
    q = select(m.Card).where(m.Card.card_type.in_(["finding", "algorithm", "concept"]))
    if stack_id:
        q = q.where(m.Card.stack_id == stack_id)
    cards = db.scalars(q.limit(400)).all()
    toks = {c.id: set(content_tokens(f"{c.title} {c.summary}")) for c in cards}
    out = []
    for a, b in combinations(cards, 2):
        docs_a = {s.document_id for s in a.sources if s.document_id}
        docs_b = {s.document_id for s in b.sources if s.document_id}
        if not docs_a or not docs_b or docs_a == docs_b or (docs_a & docs_b):
            continue  # need claims backed by different documents
        sim = jaccard(toks[a.id], toks[b.id])
        if sim < 0.2:
            continue
        reasons = []
        ma = {x["name"]: x for x in (a.data or {}).get("metrics", [])}
        mb = {x["name"]: x for x in (b.data or {}).get("metrics", [])}
        for name in set(ma) & set(mb):
            if ma[name]["value"] != mb[name]["value"] and ma[name].get("unit") == mb[name].get("unit"):
                reasons.append(f"Different values for “{name}”: {ma[name]['value']:g}{ma[name].get('unit', '')} vs "
                               f"{mb[name]['value']:g}{mb[name].get('unit', '')}")
        na, nb = bool(_NEG.search(a.summary)), bool(_NEG.search(b.summary))
        if na != nb and sim >= 0.3:
            reasons.append("One statement contains negation or a comparison of lower performance and the other does not")
        if bool(_POS.search(a.summary)) != bool(_POS.search(b.summary)) and sim >= 0.35 and na != nb:
            reasons.append("Opposite performance wording")
        if reasons:
            out.append({"card_a": a.id, "card_b": b.id, "title_a": a.title, "title_b": b.title,
                        "summary_a": a.summary, "summary_b": b.summary, "similarity": round(sim, 2),
                        "reasons": reasons, "status": "possible contradiction — needs human review"})
    return sorted(out, key=lambda x: -x["similarity"])[:limit]
