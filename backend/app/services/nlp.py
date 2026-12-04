"""Small, dependency-free text utilities: tokenising, BM25, keyphrases, entities, sentences."""
import math
import re
from collections import Counter

STOPWORDS = set(
    """a about above after again all also am an and any are as at be because been before being below between both but by
can could did do does doing down during each few for from further had has have having he her here hers him his how i if
in into is it its itself just may me might more most must my no nor not of off on once only or other our out over own
same she should so some such than that the their theirs them then there these they this those through to too under until
up use used using very was we were what when where which while who whom why will with would you your et al fig figure table
however thus therefore also within without per via based can one two three new paper results result show shown shows
section however
""".split()
)
# Words too generic to be a concept on their own (used only when choosing concept cards, not for search).
GENERIC = {"algorithm", "method", "approach", "system", "problem", "task", "note", "document", "publication", "sample",
           "synthetic", "rerun", "test", "experiment", "study", "work", "case", "step", "type", "number", "set", "kind",
           "way", "part", "example", "section", "conclusion", "evaluation", "abstract", "background", "benchmark"}
_WORD = re.compile(r"[A-Za-z][A-Za-z0-9\-]*|\d+(?:\.\d+)?")


def tokenize(text: str) -> list[str]:
    return [t.lower() for t in _WORD.findall(text)]


def content_tokens(text: str) -> list[str]:
    return [stem(t) for t in tokenize(text) if t not in STOPWORDS and len(t) > 1 and not t.replace(".", "").isdigit()]


def stem(tok: str) -> str:
    """Very light plural/suffix stripping so 'algorithms' matches 'algorithm'."""
    for suf in ("ies", "es", "s"):
        if tok.endswith(suf) and len(tok) - len(suf) >= 4:
            return tok[: -len(suf)] + ("y" if suf == "ies" else "")
    return tok


def split_sentences(text: str) -> list[str]:
    flat = re.sub(r"\s*\n\s*", " ", text)
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(\[])", flat)
    return [p.strip() for p in parts if len(p.strip()) > 20]


class BM25:
    """Okapi BM25 over a list of documents (strings). In-memory; rebuilt per query on the current corpus."""

    def __init__(self, docs: list[str], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.tf = [Counter(content_tokens(d)) for d in docs]
        self.len = [sum(c.values()) for c in self.tf]
        self.avg = (sum(self.len) / len(docs)) if docs else 0.0
        df: Counter = Counter()
        for c in self.tf:
            df.update(c.keys())
        n = len(docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def scores(self, query: str) -> list[float]:
        q = content_tokens(query)
        out = []
        for i, tf in enumerate(self.tf):
            s = 0.0
            denom_norm = 1 - self.b + self.b * (self.len[i] / self.avg if self.avg else 0)
            for t in q:
                f = tf.get(t, 0)
                if f:
                    s += self.idf.get(t, 0) * (f * (self.k1 + 1)) / (f + self.k1 * denom_norm)
            out.append(s)
        return out


def keyphrases(text: str, top: int = 12) -> list[str]:
    """Rank unigrams and bigrams by frequency, with a boost for bigrams. Returns display-case phrases."""
    words = _WORD.findall(text)
    lowered = [w.lower() for w in words]
    uni: Counter = Counter()
    bi: Counter = Counter()
    forms: dict[str, Counter] = {}
    for i, w in enumerate(lowered):
        ok = w not in STOPWORDS and len(w) > 2 and not w[0].isdigit()
        if ok:
            uni[stem(w)] += 1
            forms.setdefault(stem(w), Counter())[words[i]] += 1
        if i + 1 < len(lowered):
            w2 = lowered[i + 1]
            if ok and w2 not in STOPWORDS and len(w2) > 2 and not w2[0].isdigit():
                key = f"{stem(w)} {stem(w2)}"
                bi[key] += 1
                forms.setdefault(key, Counter())[f"{words[i]} {words[i + 1]}"] += 1
    scored: list[tuple[float, str]] = []
    for k, c in bi.items():
        if c >= 2:
            scored.append((c * 2.2, k))
    for k, c in uni.items():
        if c >= 3 and k not in GENERIC and stem(k) not in GENERIC:
            scored.append((float(c), k))
    scored.sort(key=lambda x: (-x[0], x[1]))
    chosen: list[str] = []
    for _, k in scored:
        parts = set(k.split())
        if all(p in GENERIC or stem(p) in GENERIC for p in parts):
            continue
        # skip unigrams already covered by a chosen bigram
        if any(parts <= set(c.split()) and k != c for c in chosen):
            continue
        chosen.append(k)
        if len(chosen) >= top:
            break

    def surface(k: str) -> str:
        fs = forms[k]
        mixed = [f for f in fs if any(ch.isupper() for ch in f[1:])]  # acronyms / CamelCase keep their casing
        return max(mixed, key=lambda f: fs[f]) if mixed else max(fs, key=lambda f: fs[f]).lower()

    return [surface(k) for k in chosen]


_ENT_PHRASE = re.compile(r"\b(?:[A-Z][a-zA-Z0-9\-]+)(?:\s+(?:[A-Z][a-zA-Z0-9\-]+|of|and)){0,3}\b")
_ACRONYM = re.compile(r"(?<![\w\-])[A-Z][A-Z0-9]{1,7}(?:-[A-Z0-9]+)?\b")
_ENT_STOP = {"The", "This", "These", "We", "In", "For", "Our", "It", "However", "Figure", "Table", "Section", "A", "An"}


def entities(text: str, top: int = 15) -> list[dict]:
    """Capitalised names and acronyms that appear at least twice (excluding sentence-initial common words)."""
    counts: Counter = Counter()
    for m in _ENT_PHRASE.finditer(text):
        ph = m.group(0).strip()
        words = ph.split()
        while words and words[0] in _ENT_STOP:
            words = words[1:]
        while words and words[-1] in {"of", "and"}:
            words = words[:-1]
        if not words:
            continue
        ph = " ".join(words)
        if len(ph) < 3 or ph.lower() in STOPWORDS:
            continue
        counts[ph] += 1
    for m in _ACRONYM.finditer(text):
        counts[m.group(0)] += 1
    out = [{"name": k, "count": v} for k, v in counts.most_common(top * 3) if v >= 2]
    # drop single words that are a part of a longer chosen entity
    names = [e["name"] for e in out]
    out = [e for e in out if not any(e["name"] != n and e["name"] in n.split() and counts[n] >= e["count"] for n in names)]
    return out[:top]


def jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def norm_title(title: str) -> str:
    """Merge key for cards. Short mixed-case names (mAP vs map) stay distinct."""
    if len(title) <= 8 and any(ch.isupper() for ch in title[1:]):
        return title
    return " ".join(content_tokens(title))

