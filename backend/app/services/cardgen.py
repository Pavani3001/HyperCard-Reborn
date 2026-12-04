"""Document analysis -> card drafts. Pure functions over chunks; persistence happens in documents.py.

Two paths produce the same `Analysis` structure:
  * extractive: deterministic rules; every card quote is a verbatim sentence from the document.
  * llm: the provider proposes cards; every proposed quote is verified against the source text and
    unsupported cards are dropped. If the LLM fails, we fall back to extractive and say so.
"""
import logging
import re
from collections import Counter
from dataclasses import dataclass, field

from . import llm as llm_mod
from .extraction import Chunk
from .nlp import _ENT_STOP, content_tokens, entities, keyphrases, split_sentences

log = logging.getLogger("hypercard.cardgen")

MAX_LLM_CHARS = 14000


@dataclass
class Quote:
    chunk_idx: int
    page: int | None
    text: str


@dataclass
class CardDraft:
    card_type: str
    title: str
    summary: str
    content: str
    keywords: list[str]
    quotes: list[Quote]
    data: dict = field(default_factory=dict)
    aliases: list[str] = field(default_factory=list)  # surface forms used to detect mentions


@dataclass
class Analysis:
    summary: str
    keywords: list[str]
    entities: list[dict]
    drafts: list[CardDraft]
    generated_by: str
    notes: list[str] = field(default_factory=list)


@dataclass
class Sent:
    text: str
    chunk_idx: int
    page: int | None


# ---------------------------------------------------------------- helpers
def _sentences(chunks: list[Chunk]) -> list[Sent]:
    out = []
    for c in chunks:
        out += [Sent(s, c.idx, c.page) for s in split_sentences(c.text)]
    return out


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def locate_quote(chunks: list[Chunk], quote: str) -> Quote | None:
    """Return the Quote if `quote` appears verbatim (whitespace/case-insensitive) in some chunk."""
    nq = _norm(quote)
    if len(nq) < 15:
        return None
    for c in chunks:
        if nq in _norm(c.text):
            return Quote(c.idx, c.page, quote.strip())
    return None


def doc_title(filename: str, chunks: list[Chunk]) -> str:
    stem = re.sub(r"[_\-]+", " ", filename.rsplit(".", 1)[0]).strip().title()
    if chunks:
        first = chunks[0].text.strip().splitlines()[0].strip().lstrip("# ").strip()
        if 5 <= len(first) <= 150 and not first.endswith((".", ",")):
            return first
    return stem or "Untitled document"


_DEF = re.compile(r"\b(is|are|refers? to|denotes?|defined as|is called|is known as|means)\b", re.I)
_FINDING = re.compile(
    r"\b(we (?:show|find|found|demonstrate|observe|observed|report|achieve|achieved)|results? (?:show|indicate|demonstrate|suggest)|"
    r"outperform\w*|achiev\w+|improv\w+|reduc\w+|increas\w+|decreas\w+|significant\w*|accuracy|error rate|faster|slower|"
    r"conclude\w*|demonstrat\w+)\b", re.I)
_NUM = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)\s?(%|ms|fps|cm|mm|km|m|s|x|×)?(?![\w])")
_UNIT_NAMES = {"fps": "frame rate", "ms": "latency", "%": "percent"}
_ALGO_SUFFIX = r"algorithm|method|approach|network|model|framework|technique|planner|filter|detector|architecture"
_ALGO_A = re.compile(rf"\b((?:[A-Z][\w\-\*]*)(?:\s[A-Z][\w\-\*]*){{0,2}})\s+({_ALGO_SUFFIX})\b")
_DATA_A = re.compile(r"\b((?:[A-Z][\w\-]*)(?:\s[A-Z][\w\-]*){0,2})\s+(dataset|benchmark|corpus)\b")
_DEFINED = re.compile(r"\b((?:[A-Z][\w\-]+)(?:[ \t](?:[A-Z][\w\-]+|and|of|for)){1,6})[ \t]*\(([A-Z][A-Za-z0-9\*\-]{1,9})\)")
_BAD_NAME = _ENT_STOP | {"Each", "Another", "Such", "Their", "Its", "Both", "Many", "Some", "Most", "Existing", "Proposed", "Abstract", "Introduction", "Conclusion", "Methods", "Evaluation", "Background", "Experiments", "Algorithms"}
_GENERIC_WORDS = {"algorithm", "dataset", "method", "approach", "network", "model", "framework", "technique", "benchmark"}


def _title_case(phrase: str) -> str:
    return " ".join(w if any(ch.isupper() for ch in w[1:]) or w.isupper() else w.capitalize() for w in phrase.split())


def _core_tokens(text: str) -> set[str]:
    """Content tokens minus generic type words ('Dijkstra Algorithm' -> {'dijkstra'})."""
    return {t for t in content_tokens(text) if t not in _GENERIC_WORDS}


def _clean_name(name: str) -> str | None:
    words = name.split()
    while words and words[0] in _BAD_NAME:
        words = words[1:]
    if not words:
        return None
    n = " ".join(words)
    return n if len(n) >= 2 else None


def extract_metrics(sentence: str) -> list[dict]:
    """Numbers with units and a nearby noun as the metric name. Stored in card.data for calculation actions."""
    metrics = []
    for m in _NUM.finditer(sentence):
        val, unit = m.group(1), m.group(2) or ""
        if not unit and "." not in val and len(val) <= 2:
            continue  # bare small integers are rarely metrics
        before = [t for t in re.findall(r"[A-Za-z][A-Za-z\-]*", sentence[: m.start()])][-5:]
        words = [w for w in before if w.lower() not in {"of", "by", "to", "at", "is", "was", "an", "a", "the", "and", "in", "than", "from", "up"}]
        name = words[-1].lower() if words else _UNIT_NAMES.get(unit, "value")
        if name in {"achieves", "achieved", "reaches", "reached", "runs", "ran"}:
            name = _UNIT_NAMES.get(unit, "value")
        metrics.append({"name": name, "value": float(val), "unit": unit, "context": sentence[:240]})
    return metrics[:6]


def _mentions(sents: list[Sent], aliases: list[str]) -> list[Sent]:
    pats = [re.compile(rf"(?<![\w]){re.escape(a)}(?![\w])", re.I if len(a) > 4 else 0) for a in aliases if a]
    return [s for s in sents if any(p.search(s.text) for p in pats)]


def _quotes(sents: list[Sent], n: int = 3) -> list[Quote]:
    return [Quote(s.chunk_idx, s.page, s.text) for s in sents[:n]]


# ---------------------------------------------------------------- extractive analysis
def summarize_extractive(sents: list[Sent], kws: list[str], n: int = 4) -> str:
    if not sents:
        return ""
    weights = Counter()
    for k in kws:
        for t in content_tokens(k):
            weights[t] += 1
    scored = []
    for i, s in enumerate(sents):
        toks = content_tokens(s.text)
        if not toks or not 40 <= len(s.text) <= 400:
            continue
        score = sum(weights.get(t, 0) for t in set(toks)) / (len(toks) ** 0.5)
        if i < 8:
            score *= 1.2  # abstracts/intros come first
        scored.append((score, i))
    top = sorted(sorted(scored, reverse=True)[:n], key=lambda x: x[1])
    return " ".join(sents[i].text for _, i in top)


def analyze_extractive(filename: str, chunks: list[Chunk]) -> Analysis:
    sents = _sentences(chunks)
    full = "\n".join(c.text for c in chunks)
    kws = keyphrases(full, top=14)
    ents = entities(full, top=12)
    summary = summarize_extractive(sents, kws)
    title = doc_title(filename, chunks)
    drafts: list[CardDraft] = []
    used: set[str] = set()

    def reserve(name: str) -> bool:
        key = " ".join(content_tokens(name)) or name.lower()
        if key in used:
            return False
        used.add(key)
        return True

    # Paper card
    if summary:
        first = Quote(chunks[0].idx, chunks[0].page, sents[0].text if sents else chunks[0].text[:300])
        drafts.append(CardDraft("paper", title, summary, f"{summary}\n\nKey terms: {', '.join(kws[:10])}.",
                                kws[:8], [first], aliases=[title]))
        reserve(title)

    # Algorithms and datasets
    algo_counts: Counter = Counter()
    for m in _ALGO_A.finditer(full):
        n = _clean_name(m.group(1))
        if n:
            algo_counts[(n, m.group(2).lower())] += 1
    data_counts: Counter = Counter()
    for m in _DATA_A.finditer(full):
        n = _clean_name(m.group(1))
        if n:
            data_counts[(n, m.group(2).lower())] += 1
    defined: dict[str, str] = {}
    for m in _DEFINED.finditer(full):
        nm = _clean_name(m.group(1))
        if nm and len(nm.split()) >= 2:
            defined[m.group(2)] = nm

    def add_entity_card(ctype: str, display: str, aliases: list[str], kind_word: str):
        if not reserve(display):
            return
        ms = _mentions(sents, aliases)
        if not ms:
            return
        defn = next((s for s in ms if _DEF.search(s.text)), ms[0])
        ckws = [k for k in kws if any(t in content_tokens(" ".join(x.text for x in ms[:6])) for t in content_tokens(k))][:6]
        data: dict = {}
        metrics = [mt for s in ms[:6] for mt in extract_metrics(s.text)][:8]
        if metrics:
            data["metrics"] = metrics
        content = "\n".join(f"- {s.text}" for s in ms[:5])
        drafts.append(CardDraft(ctype, display, defn.text, f"{kind_word} mentioned in the document:\n{content}",
                                ckws or [display], _quotes([defn] + [s for s in ms if s is not defn], 3), data, aliases))

    # Terms defined with an acronym come first so the acronym is not emitted a second time as its own card.
    for acr, full_name in defined.items():
        if len(_mentions(sents, [acr])) >= 2 or len(_mentions(sents, [full_name])) >= 2:
            low = full_name.lower()
            ctype = "dataset" if re.search(r"dataset|benchmark|corpus|challenge", low) else (
                "algorithm" if re.search(r"algorithm|network|tree|filter|planner|search|detector|model", low) else "concept")
            reserve(acr)
            add_entity_card(ctype, f"{full_name} ({acr})", [full_name, acr], "Term")
    for (n, kind), c in algo_counts.most_common(8):
        if c >= 2:
            add_entity_card("algorithm", n, [n, f"{n} {kind}"], "Method")
    for (n, kind), c in data_counts.most_common(4):
        add_entity_card("dataset", n, [n], "Dataset")

    # Concepts
    for phrase in kws:
        if len(drafts) >= 22:
            break
        if sum(1 for d in drafts if d.card_type == "concept") >= 8:
            break
        toks = set(content_tokens(phrase))
        core = _core_tokens(phrase)
        if not core:
            continue
        # skip phrases already covered by a card (either direction): 'Dijkstra Algorithm' vs 'Dijkstra'
        if any(core <= _core_tokens(d.title) or (_core_tokens(d.title) and _core_tokens(d.title) <= core)
               for d in drafts if d.card_type != "paper"):
            continue
        title_c = _title_case(phrase)
        if not reserve(title_c):
            continue
        ms = [s for s in sents if toks <= set(content_tokens(s.text))]
        if not ms:
            continue
        defn = next((s for s in ms if _DEF.search(s.text) and phrase.split()[0].lower() in s.text.lower()), ms[0])
        rest = [s for s in ms if s is not defn][:3]
        drafts.append(CardDraft("concept", title_c, defn.text, "\n".join(f"- {s.text}" for s in [defn] + rest),
                                [phrase] + [k for k in kws if k != phrase][:3], _quotes([defn] + rest),
                                aliases=[phrase, title_c]))

    # Entities: recurring proper names / acronyms not already covered by another card
    n_entities = 0
    for e in ents:
        if n_entities >= 4:
            break
        name = e["name"]
        if e["count"] < 3 or not reserve(name) or any(_core_tokens(name) <= _core_tokens(d.title) for d in drafts if _core_tokens(name)):
            continue
        ms = _mentions(sents, [name])
        if len(ms) < 2:
            continue
        drafts.append(CardDraft("entity", name, ms[0].text, "\n".join(f"- {s.text}" for s in ms[:4]),
                                [k for k in kws if set(content_tokens(k)) & set(content_tokens(ms[0].text))][:4],
                                _quotes(ms, 3), aliases=[name]))
        n_entities += 1

    # Findings
    cands = []
    for s in sents:
        if 50 <= len(s.text) <= 380:
            hits = len(_FINDING.findall(s.text))
            nums = len(extract_metrics(s.text))
            if hits and (nums or hits >= 2):
                cands.append((hits + nums * 1.5, s))
    for _, s in sorted(cands, key=lambda x: -x[0])[:6]:
        words = s.text.split()
        title_f = " ".join(words[:9]).rstrip(",;:") + ("…" if len(words) > 9 else "")
        if not reserve(title_f):
            continue
        sk = [k for k in kws if set(content_tokens(k)) & set(content_tokens(s.text))][:5]
        met = extract_metrics(s.text)
        drafts.append(CardDraft("finding", title_f, s.text, s.text, sk, [Quote(s.chunk_idx, s.page, s.text)],
                                {"metrics": met} if met else {}, aliases=[]))

    # Questions: one per top concept, answered only by the passage that defines it
    for d in [d for d in drafts if d.card_type == "concept"][:3]:
        drafts.append(CardDraft("question", f"What is {d.title}?",
                                f"Answer found in the document: {d.summary}", d.summary, d.keywords[:4],
                                list(d.quotes[:1]), aliases=[]))
    return Analysis(summary, kws, ents, drafts, "extractive")


# ---------------------------------------------------------------- LLM analysis
_SYSTEM = (
    "You extract knowledge cards from document excerpts. Use ONLY the provided text. Never add outside knowledge. "
    "Return JSON: {\"summary\": str, \"keywords\": [str], \"cards\": [{\"type\": one of "
    "[concept, paper, algorithm, dataset, finding, entity, question], \"title\": str, \"summary\": str, "
    "\"content\": str, \"keywords\": [str], \"quote\": a sentence copied VERBATIM from the text supporting the card}]}. "
    "Create 8-16 cards. Cards without a verbatim supporting quote are discarded."
)


def analyze_llm(provider: llm_mod.LLMProvider, filename: str, chunks: list[Chunk]) -> Analysis:
    text, used = "", []
    for c in chunks:
        piece = f"[page {c.page}]\n{c.text}\n\n" if c.page else f"{c.text}\n\n"
        if len(text) + len(piece) > MAX_LLM_CHARS:
            break
        text += piece
        used.append(c)
    data = llm_mod.parse_json(provider.complete(_SYSTEM, f"Document: {filename}\n\n{text}", json_mode=True))
    drafts, dropped = [], 0
    allowed = {"concept", "paper", "algorithm", "dataset", "finding", "entity", "question"}
    for raw in data.get("cards", [])[:30]:
        try:
            ctype = raw["type"] if raw.get("type") in allowed else "concept"
            q = locate_quote(chunks, str(raw.get("quote", "")))
            if q is None or not str(raw.get("title", "")).strip():
                dropped += 1
                continue
            met = extract_metrics(q.text) if ctype in {"finding", "algorithm"} else []
            drafts.append(CardDraft(ctype, str(raw["title"]).strip()[:200], str(raw.get("summary", ""))[:1000],
                                    str(raw.get("content", raw.get("summary", "")))[:6000],
                                    [str(k) for k in raw.get("keywords", [])][:10], [q],
                                    {"metrics": met} if met else {}, aliases=[str(raw["title"])]))
        except (KeyError, TypeError):
            dropped += 1
    if not drafts:
        raise llm_mod.LLMError("The LLM returned no cards with verifiable quotes.")
    notes = [f"{dropped} LLM-proposed card(s) were discarded because their supporting quote was not found in the document."] if dropped else []
    kws = [str(k) for k in data.get("keywords", [])][:14] or keyphrases("\n".join(c.text for c in chunks), 14)
    full = "\n".join(c.text for c in chunks)
    return Analysis(str(data.get("summary", ""))[:2000], kws, entities(full, 12), drafts, provider.name, notes)


def analyze(filename: str, chunks: list[Chunk]) -> Analysis:
    provider = llm_mod.get_provider()
    if provider:
        try:
            a = analyze_llm(provider, filename, chunks)
            if not a.summary:
                a.summary = summarize_extractive(_sentences(chunks), a.keywords)
                a.notes.append("Document summary was produced by extraction because the LLM returned none.")
            return a
        except llm_mod.LLMError as exc:
            log.warning("LLM analysis failed, using extractive mode: %s", exc)
            a = analyze_extractive(filename, chunks)
            a.notes.append(f"LLM analysis failed ({exc}); extractive mode was used instead.")
            return a
    return analyze_extractive(filename, chunks)
