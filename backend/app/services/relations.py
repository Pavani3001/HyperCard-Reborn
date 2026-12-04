"""Relationship rules: dedupe, validation, and evidence-backed suggestions."""
import re
from itertools import combinations

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .. import models as m
from .cardgen import Sent, _core_tokens, _mentions
from .cards import log_activity
from .nlp import content_tokens, jaccard

_LABEL_RULES = [
    (re.compile(r"\b(compared (?:to|with)|versus|vs\.?|outperform\w*)\b", re.I), "compared with"),
    (re.compile(r"\b(evaluated (?:on|using)|tested on|trained on)\b", re.I), "evaluated on"),
    (re.compile(r"\b(based on|builds? on|extends?|uses?|using|relies on|combin\w+|integrat\w+)\b", re.I), "uses"),
    (re.compile(r"\b(part of|component of|consists? of|includes?)\b", re.I), "part of"),
]


MAX_AI_EDGES = 4  # per card, per document, for co-occurrence suggestions


KNOWLEDGE_TYPES = {"concept", "algorithm", "dataset", "entity"}


def _kw(c: m.Card) -> set[str]:
    toks = set(content_tokens(c.title))
    for k in c.keywords or []:
        toks |= set(content_tokens(k))
    return toks


def pair_exists(db: Session, a: int, b: int, include_rejected: bool = False) -> m.Relationship | None:
    q = select(m.Relationship).where(
        or_(
            (m.Relationship.source_card_id == a) & (m.Relationship.target_card_id == b),
            (m.Relationship.source_card_id == b) & (m.Relationship.target_card_id == a),
        )
    )
    if not include_rejected:
        q = q.where(m.Relationship.status != "rejected")
    return db.scalars(q).first()


def create_relationship(db: Session, *, source: int, target: int, label: str, origin: str, status: str,
                        evidence: str = "", document_id: int | None = None, page: int | None = None,
                        confidence: float | None = None) -> m.Relationship | None:
    """Returns None if the edge would be a self-loop or duplicate an existing, non-rejected edge for the pair."""
    if origin == "ai":
        status = "suggested"  # AI output is always a suggestion until a human approves it
    if source == target:
        return None
    if pair_exists(db, source, target):
        return None
    # a previously rejected identical edge is revived instead of duplicated
    old = db.scalar(select(m.Relationship).where(
        m.Relationship.source_card_id == source, m.Relationship.target_card_id == target, m.Relationship.label == label))
    if old:
        if origin == "ai":
            return None  # never resurrect a rejection automatically
        old.status, old.origin, old.evidence = status, origin, evidence
        return old
    rel = m.Relationship(source_card_id=source, target_card_id=target, label=label.strip()[:80] or "related to",
                         origin=origin, status=status, evidence=evidence[:1200], evidence_document_id=document_id,
                         evidence_page=page, confidence=confidence)
    db.add(rel)
    db.flush()
    return rel


def _label_for(sentence: str) -> str:
    for pat, label in _LABEL_RULES:
        if pat.search(sentence):
            return label
    return "related to"


def suggest_for_cards(db: Session, new_cards: list[tuple[m.Card, list[str]]], sents: list[Sent],
                      doc: m.Document) -> int:
    """`new_cards` holds (card, aliases). Creates AI relationships with evidence. Returns count created."""
    created = 0
    by_card = {c.id: (c, al) for c, al in new_cards}

    # 1) structural: paper -> algorithm/dataset/finding (evidence = the card's first quote)
    paper = next((c for c, _ in new_cards if c.card_type == "paper"), None)
    labels = {"algorithm": "describes", "dataset": "uses dataset", "finding": "reports"}
    if paper:
        for c, _ in new_cards:
            if c.card_type in labels and c.sources:
                s = c.sources[0]
                r = create_relationship(db, source=paper.id, target=c.id, label=labels[c.card_type], origin="ai",
                                        status="suggested", evidence=s.quote, document_id=doc.id, page=s.page, confidence=0.9)
                created += bool(r)
    # question -> concept it asks about
    for c, _ in new_cards:
        if c.card_type == "question":
            title = c.title.removeprefix("What is ").rstrip("?")
            target = next((x for x, _ in new_cards if x.card_type == "concept" and x.title == title), None)
            if target and c.sources:
                r = create_relationship(db, source=c.id, target=target.id, label="asks about", origin="ai", status="suggested",
                                        evidence=c.sources[0].quote, document_id=doc.id, page=c.sources[0].page, confidence=0.9)
                created += bool(r)

    # 2) co-occurrence in the same sentence between content cards (strongest few per card)
    content = [(c, al) for c, al in new_cards if c.card_type in {"concept", "algorithm", "dataset", "entity"} and al]
    sent_hits = {c.id: {id(s) for s in _mentions(sents, al)} for c, al in content}
    cands = []
    for (a, _), (b, _) in combinations(content, 2):
        ta, tb = _core_tokens(a.title), _core_tokens(b.title)
        if not ta or not tb or ta <= tb or tb <= ta:
            continue  # one title contains the other: the link would be meaningless
        shared = sent_hits[a.id] & sent_hits[b.id]
        if not shared:
            continue
        s = next(x for x in sents if id(x) in shared)
        low = s.text.lower()
        src, tgt = (a, b) if low.find(a.title.split(" (")[0].lower()) <= low.find(b.title.split(" (")[0].lower()) else (b, a)
        cands.append((len(shared), a, b, src, tgt, s))
    degree: dict[int, int] = {}
    for n_shared, a, b, src, tgt, s in sorted(cands, key=lambda x: -x[0]):
        if degree.get(a.id, 0) >= MAX_AI_EDGES or degree.get(b.id, 0) >= MAX_AI_EDGES:
            continue
        label = _label_for(s.text)
        if label == "evaluated on" and "dataset" not in (src.card_type, tgt.card_type):
            label = "related to"
        r = create_relationship(db, source=src.id, target=tgt.id, label=label, origin="ai", status="suggested",
                                evidence=s.text, document_id=doc.id, page=s.page, confidence=round(min(0.95, 0.55 + 0.1 * n_shared), 2))
        if r:
            created += 1
            degree[a.id] = degree.get(a.id, 0) + 1
            degree[b.id] = degree.get(b.id, 0) + 1
    # 3) similarity to cards already in the stack (typically from other documents)
    new_ids = set(by_card)
    stack_id = next(iter(by_card.values()))[0].stack_id if by_card else None
    if stack_id is not None:
        existing = db.scalars(select(m.Card).where(m.Card.stack_id == stack_id, m.Card.id.notin_(new_ids),
                                                   m.Card.card_type.in_(list(KNOWLEDGE_TYPES)))).all()
        for c, _ in new_cards:
            if c.card_type not in KNOWLEDGE_TYPES:
                continue
            ck = _kw(c)
            scored = []
            for e in existing:
                if e.document_id == c.document_id:
                    continue
                tc, te = _core_tokens(c.title), _core_tokens(e.title)
                if tc <= te or te <= tc:
                    continue  # same name, or one title contains the other
                ek = _kw(e)
                shared = sorted(ck & ek)
                if (_core_tokens(c.title) & _core_tokens(e.title)) or jaccard(ck, ek) >= 0.4:
                    scored.append((len(shared) + jaccard(ck, ek), e, shared))
            for _, e, shared in sorted(scored, key=lambda x: -x[0])[:2]:
                r = create_relationship(db, source=c.id, target=e.id, label="similar to", origin="ai", status="suggested",
                                        evidence="Shared terms across documents: " + ", ".join(shared[:6]),
                                        confidence=0.5)
                created += bool(r)
    if created:
        log_activity(db, "relationship", "suggested", f"{created} relationship(s) generated from {doc.filename}", doc.id)
    return created

