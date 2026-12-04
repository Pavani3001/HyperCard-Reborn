"""Knowledge assistant: retrieval (BM25 over chunks + cards), graph-aware evidence, cited answers.

Answers are never produced without retrieved evidence. In extractive mode the answer is assembled from verbatim
sentences. With an LLM the model only sees the numbered sources and its citations are validated.
"""
import logging
import re
from collections import deque

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .. import models as m
from . import llm as llm_mod
from .nlp import BM25, content_tokens, split_sentences

log = logging.getLogger("hypercard.assistant")
MIN_SCORE = 1.2
NO_ANSWER = ("I could not find this in your uploaded knowledge. Try rephrasing, or upload a document that covers it. "
             "I only answer from your documents and cards.")

_REL_PATTERNS = [
    re.compile(r"how (?:are|is|do|does) (.+?) (?:and|with|to) (.+?)(?: (?:related|connected|linked|relate|connect))?\s*\??$", re.I),
    re.compile(r"(?:relationship|relation|connections?|links?|differences?) (?:exists? |exist )?between (.+?) and (.+?)\s*[?.]?$", re.I),
    re.compile(r"(?:compare|contrast) (.+?) (?:and|with|to|vs\.?|versus) (.+?)\s*[?.]?$", re.I),
]
_OVERVIEW = re.compile(r"\b(main|key|major|core|important) (concepts?|topics?|ideas?|themes?)\b|\boverview\b|what (?:do|does) (?:my|the) (?:documents?|papers?)", re.I)
_WHICH_DOCS = re.compile(r"\bwhich (?:papers?|documents?|docs?|files?|sources?)\b", re.I)
_COMPARE = re.compile(r"\b(compare|comparison|differences?|versus|vs\.?)\b", re.I)


def _strip_q(term: str) -> str:
    term = re.sub(r"^(the|a|an)\s+", "", term.strip(), flags=re.I)
    return re.sub(r"\b(these|two|concepts?|algorithms?|methods?)\b", "", term, flags=re.I).strip(" ?.,") or term


def _covers(text: str, term: str) -> bool:
    toks = set(content_tokens(term))
    return bool(toks) and toks <= set(content_tokens(text))


class Evidence:
    def __init__(self):
        self.items: list[dict] = []
        self._seen: set = set()

    def add(self, **kw) -> int:
        key = (kw.get("kind"), kw.get("card_id"), kw.get("document_id"), kw.get("quote", "")[:80])
        if key in self._seen:
            return next(i["n"] for i in self.items if (i["kind"], i.get("card_id"), i.get("document_id"), i["quote"][:80]) == key)
        self._seen.add(key)
        n = len(self.items) + 1
        self.items.append({"n": n, **kw})
        return n


def _load(db: Session, stack_id: int | None):
    qd = select(m.DocumentChunk, m.Document).join(m.Document).where(m.Document.status == "processed")
    qc = select(m.Card)
    if stack_id:
        qd = qd.where(m.Document.stack_id == stack_id)
        qc = qc.where(m.Card.stack_id == stack_id)
    return db.execute(qd).all(), db.scalars(qc).all()


def _card_source(card: m.Card) -> dict:
    s = card.sources[0] if card.sources else None
    return {"document_id": s.document_id if s else None, "document_name": s.document_name if s else "",
            "page": s.page if s else None}


def _best_sentence(text: str, query: str) -> str:
    q = set(content_tokens(query))
    best, score = "", 0.0
    for s in split_sentences(text) or [text]:
        t = set(content_tokens(s))
        sc = len(q & t) / (len(t) ** 0.3 or 1)
        if sc > score:
            best, score = s, sc
    return best


def _path(db: Session, a_ids: list[int], b_ids: list[int], card_ids: set[int]) -> list[m.Relationship] | None:
    rels = db.scalars(select(m.Relationship).where(
        m.Relationship.status != "rejected", m.Relationship.source_card_id.in_(card_ids),
        m.Relationship.target_card_id.in_(card_ids))).all()
    adj: dict[int, list[tuple[int, m.Relationship]]] = {}
    for r in rels:
        adj.setdefault(r.source_card_id, []).append((r.target_card_id, r))
        adj.setdefault(r.target_card_id, []).append((r.source_card_id, r))
    best = None
    for a in a_ids:
        seen, dq = {a}, deque([(a, [])])
        while dq:
            node, path = dq.popleft()
            if node in b_ids and path:
                best = path if best is None or len(path) < len(best) else best
                break
            if len(path) >= 3:
                continue
            for nxt, r in adj.get(node, []):
                if nxt not in seen:
                    seen.add(nxt)
                    dq.append((nxt, path + [r]))
    return best


def ask(db: Session, question: str, stack_id: int | None = None) -> dict:
    chunk_rows, cards = _load(db, stack_id)
    if not chunk_rows and not cards:
        return _unanswered("There is no knowledge to search yet. Upload a document or create cards first.")

    texts = [c.text for c, _ in chunk_rows]
    ctexts = [f"{c.title} {c.title} {c.summary} {c.content} {' '.join(c.keywords or [])}" for c in cards]
    cs = BM25(texts).scores(question) if texts else []
    ks = BM25(ctexts).scores(question) if ctexts else []
    top_chunks = sorted(((s, i) for i, s in enumerate(cs) if s >= MIN_SCORE), reverse=True)[:5]
    top_cards = sorted(((s, i) for i, s in enumerate(ks) if s >= MIN_SCORE), reverse=True)[:4]
    ev = Evidence()
    lines: list[str] = []
    intent = "passages"

    rel_terms = next(((_strip_q(m_.group(1)), _strip_q(m_.group(2))) for p in _REL_PATTERNS if (m_ := p.search(question.strip()))), None)

    if rel_terms and not _OVERVIEW.search(question):
        intent = "relation"
        lines = _relation(db, rel_terms, chunk_rows, cards, ev, bool(_COMPARE.search(question)))
    elif _OVERVIEW.search(question):
        intent = "overview"
        lines = _overview(db, chunk_rows, cards, ev)
    elif _WHICH_DOCS.search(question) and top_chunks:
        intent = "documents"
        lines = _which_docs(question, chunk_rows, cs, ev)

    if intent == "relation" and not ev.items:
        intent = "passages"
    if intent == "passages":
        for s, i in top_chunks[:4]:
            chunk, doc = chunk_rows[i]
            sent = _best_sentence(chunk.text, question)
            if sent:
                n = ev.add(kind="passage", title=doc.filename, document_id=doc.id, document_name=doc.filename,
                           page=chunk.page, quote=sent, card_id=None, score=round(s, 2))
                lines.append(f"- {sent} [{n}]")
        for s, i in top_cards[:2]:
            c = cards[i]
            n = ev.add(kind="card", title=c.title, card_id=c.id, quote=c.summary or c.title, score=round(s, 2),
                       **_card_source(c))
            lines.append(f"- Card “{c.title}”: {c.summary or c.content[:200]} [{n}]")

    if not ev.items:
        return _unanswered(NO_ANSWER)

    extractive = {"answer": ("Here is what your uploaded knowledge says (extracted verbatim, no generated text):\n"
                             + "\n".join(lines)), "mode": "extractive"}
    provider = llm_mod.get_provider()
    result = extractive
    note = None
    if provider:
        try:
            result = {"answer": _llm_answer(provider, question, ev.items, lines), "mode": provider.name}
        except llm_mod.LLMError as exc:
            note = f"LLM unavailable ({exc}); showing extractive evidence instead."
    return {"answered": True, "intent": intent, "citations": ev.items, "note": note, **result}


def _unanswered(msg: str) -> dict:
    return {"answered": False, "intent": "none", "citations": [], "note": None, "answer": msg, "mode": "extractive"}


def _llm_answer(provider, question: str, items: list[dict], lines: list[str]) -> str:
    src = "\n".join(f"[{i['n']}] ({i.get('document_name') or i['title']}"
                    f"{', p.' + str(i['page']) if i.get('page') else ''}) {i['quote']}" for i in items)
    system = ("Answer the question using ONLY the numbered sources. Cite sources like [1]. If the sources do not "
              "contain the answer, say you could not find it. Do not use outside knowledge.")
    out = provider.complete(system, f"Sources:\n{src}\n\nQuestion: {question}").strip()
    valid = {i["n"] for i in items}
    cited = {int(x) for x in re.findall(r"\[(\d+)\]", out)}
    if not out:
        raise llm_mod.LLMError("empty answer")
    if cited - valid:
        out = re.sub(r"\[(\d+)\]", lambda mo: mo.group(0) if int(mo.group(1)) in valid else "", out)
    return out


def _overview(db: Session, chunk_rows, cards: list[m.Card], ev: Evidence) -> list[str]:
    deg: dict[int, int] = {}
    for r in db.scalars(select(m.Relationship).where(m.Relationship.status != "rejected")).all():
        deg[r.source_card_id] = deg.get(r.source_card_id, 0) + 1
        deg[r.target_card_id] = deg.get(r.target_card_id, 0) + 1
    pool = [c for c in cards if c.card_type in {"concept", "algorithm", "dataset"}]
    ranked = sorted(pool, key=lambda c: (-(deg.get(c.id, 0) + len(c.sources)), c.title))[:8]
    lines = []
    for c in ranked:
        n = ev.add(kind="card", title=c.title, card_id=c.id, quote=c.summary or c.title, **_card_source(c))
        lines.append(f"- **{c.title}** ({c.card_type}): {c.summary[:220]} [{n}]")
    docs = {d.id: d for _, d in chunk_rows}
    for d in list(docs.values())[:5]:
        if d.summary:
            n = ev.add(kind="document", title=d.filename, document_id=d.id, document_name=d.filename, page=None,
                       quote=d.summary[:400], card_id=None)
            lines.append(f"- Document **{d.filename}**: {d.summary[:220]} [{n}]")
    return lines


def _which_docs(question: str, chunk_rows, scores: list[float], ev: Evidence) -> list[str]:
    best: dict[int, tuple[float, int]] = {}
    for i, s in enumerate(scores):
        if s >= MIN_SCORE:
            did = chunk_rows[i][1].id
            tot, bi = best.get(did, (0.0, i))
            best[did] = (tot + s, i if s > scores[bi] else bi)
    lines = []
    for did, (tot, i) in sorted(best.items(), key=lambda kv: -kv[1][0])[:6]:
        chunk, doc = chunk_rows[i]
        sent = _best_sentence(chunk.text, question) or chunk.text[:200]
        n = ev.add(kind="passage", title=doc.filename, document_id=doc.id, document_name=doc.filename,
                   page=chunk.page, quote=sent, card_id=None, score=round(tot, 2))
        lines.append(f"- **{doc.filename}**{f' (p.{chunk.page})' if chunk.page else ''}: {sent} [{n}]")
    return lines


def _relation(db: Session, terms: tuple[str, str], chunk_rows, cards: list[m.Card], ev: Evidence, compare: bool) -> list[str]:
    a, b = terms
    lines: list[str] = []
    found: dict[str, list[m.Card]] = {}
    for t in (a, b):
        ts = BM25([f"{c.title} {c.title} {c.summary} {' '.join(c.keywords or [])}" for c in cards]).scores(t) if cards else []
        found[t] = [cards[i] for _, i in sorted(((s, i) for i, s in enumerate(ts) if s >= MIN_SCORE), reverse=True)[:3]]
    if compare:
        for t in (a, b):
            for c in found[t][:1]:
                n = ev.add(kind="card", title=c.title, card_id=c.id, quote=c.summary or c.title, **_card_source(c))
                met = ", ".join(f"{x['name']} {x['value']:g}{x['unit']}" for x in (c.data or {}).get("metrics", [])[:3])
                lines.append(f"- **{c.title}** ({c.card_type}): {c.summary[:240]}{' Metrics: ' + met if met else ''} [{n}]")
    if found[a] and found[b]:
        ids = {c.id for c in cards}
        path = _path(db, [c.id for c in found[a]], [c.id for c in found[b]], ids)
        by_id = {c.id: c for c in cards}
        if path:
            for r in path:
                n = ev.add(kind="relationship", title=f"{by_id[r.source_card_id].title} → {by_id[r.target_card_id].title}",
                           card_id=r.source_card_id, document_id=r.evidence_document_id, document_name="",
                           page=r.evidence_page, quote=r.evidence or r.label)
                status = "" if r.status == "approved" else " (suggested, not yet reviewed)"
                lines.append(f"- {by_id[r.source_card_id].title} **{r.label}** {by_id[r.target_card_id].title}{status} [{n}]")
    both = [(c, d) for c, d in chunk_rows for s in split_sentences(c.text) if _covers(s, a) and _covers(s, b)]
    seen = set()
    for chunk, doc in both:
        for s in split_sentences(chunk.text):
            if _covers(s, a) and _covers(s, b) and s not in seen:
                seen.add(s)
                n = ev.add(kind="passage", title=doc.filename, document_id=doc.id, document_name=doc.filename,
                           page=chunk.page, quote=s, card_id=None)
                lines.append(f"- Passage mentioning both: {s} [{n}]")
                break
        if len(seen) >= 3:
            break
    if not lines:
        for t in (a, b):
            hits = [(c, d) for c, d in chunk_rows if _covers(c.text, t)][:1]
            for chunk, d in hits:
                s = _best_sentence(chunk.text, t)
                n = ev.add(kind="passage", title=d.filename, document_id=d.id, document_name=d.filename,
                           page=chunk.page, quote=s, card_id=None)
                lines.append(f"- “{t}” appears in {d.filename}: {s} [{n}]")
        if lines:
            lines.insert(0, f"No direct link between “{a}” and “{b}” was found in your documents. Separately:")
    return lines
