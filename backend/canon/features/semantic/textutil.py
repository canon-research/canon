"""Text helpers for the semantic layer: paragraphs, sentences, noun-ish terms."""
from __future__ import annotations

import math
import re
from collections import Counter

from ...embed import STOP

PARA = re.compile(r"\S(?:.*?\S)?(?=\n\s*\n|\s*\Z)", re.S)
SENT = re.compile(r"[^.!?]+(?:[.!?]+[\"')\]]*|$)\s*", re.S)
TOKEN = re.compile(r"[^\W\d_][\w'-]*[^\W\d_]|[^\W\d_]", re.U)
FOOT = re.compile(r"^\s*\[\^[^\]]*\]")

GENERIC = set("""chapter essay paper article book argue argued argues argument argues claim claims claimed show shows showed
shown make makes made take takes taken see seen seem seems however thus therefore also often well much many first second
third ii iii way ways part parts kind kinds point points case cases view views account accounts question questions
whether although because while since still even yet same several another within without toward towards among across
part page pages years year time times new old long large small high low great less least may might must should could
shall let say says said use used uses using find found finds put set sets get gets give given gives go goes came come
need needs needed rather like just thing things whose whom us me my myself mine you your yours one ones now then
wanted want wants recent recently sometimes require required requires link linked links left others back looking read starting concerned particular proper expression literature earlier later next previous following followed roll looks look looked based whole certain possible likely similar different various specific general real least away along together taken makes making really already almost enough former latter else
precise activities here thought think thinks believe believed treat treated treats set seem appear appears appeared return returns
""".split())
NOT_NOUNISH_SUFFIX = ("ly",)


def paragraphs(text: str) -> list[tuple[int, int, str]]:
    """(start, end, text) of each body paragraph. Footnote blocks (after a '---' rule) and note lines are dropped."""
    cut = re.search(r"^\s*---+\s*$", text, re.M)
    body_end = cut.start() if cut else len(text)
    out = []
    for m in PARA.finditer(text[:body_end]):
        t = m.group(0).strip()
        start = m.start()
        if not t or FOOT.match(t) or t.startswith("[[page") or re.match(r"Q[:.]\s", t):
            continue  # notes, page markers and an interviewer's questions are not the author's own words
        a = re.match(r"A[:.]\s+", t)
        if a:
            start, t = start + a.end(), t[a.end():]
        out.append((start, start + len(t), t))
    return out


def sentences(text: str) -> list[tuple[int, int, str]]:
    """(start, end, sentence) offsets within text."""
    out = []
    for m in SENT.finditer(text):
        s = m.group(0)
        if s.strip():
            lead = len(s) - len(s.lstrip())
            mark = re.match(r"(?:\[\^[^\]]+\])+\s*", s.lstrip())
            if mark:
                lead += mark.end()
            body = s[lead:].rstrip()
            if body:
                out.append((m.start() + lead, m.start() + lead + len(body), body))
    return out


def term_tokens(text: str) -> list[tuple[str, bool]]:
    """Lower-cased tokens with a flag for 'looks like a proper name' (capitalised, not at a sentence start)."""
    out: list[tuple[str, bool]] = []
    for _, _, s in sentences(text):
        first = True
        for m in TOKEN.finditer(s):
            w = m.group(0)
            out.append((w.lower().strip("'-"), w[:1].isupper() and not first))
            first = False
        out.append((".", False))  # sentence break, so bigrams do not span sentences
    return out


def ok_word(w: str) -> bool:
    return len(w) >= 4 and w not in STOP and w not in GENERIC and not w.endswith(NOT_NOUNISH_SUFFIX) and w.isalpha()


def doc_terms(text: str, names: set[str] | None = None) -> Counter:
    """Counts of noun-ish unigrams and bigrams in a passage."""
    c: Counter = Counter()
    prev = None
    for w, proper in term_tokens(text):
        if w == "." or proper or (names and w in names) or not ok_word(w):
            prev = None
            continue
        c[w] += 1
        if prev:
            c[prev + " " + w] += 1
        prev = w
    return c


def name_words(texts: list[str]) -> set[str]:
    """Words capitalised mid-sentence and almost never written in lower case: personal and place names."""
    cap: Counter = Counter()
    low: Counter = Counter()
    tot: Counter = Counter()
    for t in texts:
        for _, _, s in sentences(t):
            for i, m in enumerate(TOKEN.finditer(s)):
                w = m.group(0)
                k = w.lower().strip("'-")
                tot[k] += 1
                if w[:1].islower():
                    low[k] += 1
                elif i > 0:
                    cap[k] += 1
    return {w for w, n in cap.items() if n >= 1 and low[w] <= 0.2 * tot[w]}


def slugify(term: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", term.lower()).strip("-")


def tfidf_terms(docs: list[Counter], scope: list[int], top: int = 25, min_df: int = 2, min_count: int = 3) -> list[dict]:
    """Key terms for the documents indexed by `scope`, with idf taken over all `docs`."""
    n = len(docs)
    df: Counter = Counter()
    for d in docs:
        df.update(d.keys())
    tf: Counter = Counter()
    dfs: Counter = Counter()
    for i in scope:
        tf.update(docs[i])
        dfs.update(docs[i].keys())
    rows = []
    for t, cnt in tf.items():
        if dfs[t] < min_df or cnt < min_count:
            continue
        idf = math.log((n + 1) / (df[t] + 0.5))
        bonus = 1.35 if " " in t else 1.0
        rows.append({"term": t, "count": int(cnt), "passages": int(dfs[t]), "score": float((1 + math.log(cnt)) * idf * bonus)})
    rows.sort(key=lambda r: (-r["score"], r["term"]))
    out: list[dict] = []
    for r in rows:
        if " " not in r["term"] and any(r["term"] in o["term"].split() and o["count"] >= 0.6 * r["count"] for o in out):
            continue  # "credit" is folded into "moral economy of credit"-style bigrams that carry most of its uses
        if " " in r["term"] and any(set(o["term"].split()) >= set(r["term"].split()) for o in out if " " in o["term"]):
            continue
        out.append(r)
        if len(out) >= top:
            break
    for r in out:
        r["slug"] = slugify(r["term"])
    return out
