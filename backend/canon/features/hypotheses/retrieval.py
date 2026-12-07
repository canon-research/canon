"""Find passages in a project's held texts that bear on a statement: full-text search merged with embedding similarity.

Used by "test this claim against the corpus" and by the memo generators ("Ask about this author").
"""
from __future__ import annotations

import re
from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from ... import embed
from ...models import TextChunk, Thinker, Work
from ...search import search

EMBED_ALL_CAP = 1500  # embed every page of the project's texts up to this many pages; beyond it only search hits


def key_terms(text: str, n: int = 8) -> list[str]:
    """The most informative words of a statement: longer and repeated words first, stop words dropped."""
    toks = embed.tokens(text)
    freq = Counter(toks)
    uniq = sorted(freq, key=lambda w: (-(len(w) >= 5), -freq[w], -len(w), toks.index(w)))
    return uniq[:n]


def stem(w: str) -> str:
    return w[:6] if len(w) > 6 else w


def fts_query(terms: list[str]) -> str:
    return " OR ".join(f"{w[:7] if len(w) > 7 else w}*" for w in terms)


def body_text(text: str) -> str:
    """The page without its footnote block ("---" rule and "[^1]: …" lines), which would only echo citations."""
    lines = [ln for ln in (text or "").splitlines() if not re.match(r"^\s*(\[\^[^\]]+\]:|---+\s*$)", ln)]
    return "\n".join(lines).strip()


def sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z\"“‘(\[])", re.sub(r"\s+", " ", text or "").strip())
    return [p for p in parts if p]


def best_excerpt(text: str, terms: list[str], width: int = 340) -> str:
    """The run of sentences with the most term hits, trimmed to `width` characters."""
    sents = sentences(body_text(text) or text)
    if not sents:
        return (text or "")[:width]
    stems = {stem(t) for t in terms}
    hits = [sum(1 for w in embed.tokens(s) if stem(w) in stems) for s in sents]
    i = max(range(len(sents)), key=lambda k: (hits[k], -k))
    out = sents[i]
    j = i + 1
    while len(out) < width * 0.6 and j < len(sents):
        out += " " + sents[j]
        j += 1
    return out if len(out) <= width else out[:width].rsplit(" ", 1)[0] + "…"


def retrieve(db: Session, query: str, tids: list[int], limit: int = 12, fts_n: int = 60) -> list[dict]:
    """Top pages for a statement, merged from full-text search and embedding similarity (reciprocal-rank fusion).

    Each item: work_id, title, year, kind, thinker_id, thinker, page, printed_page, text, score (0-1), via.
    """
    terms = key_terms(query)
    if not tids or not terms:
        return []
    fts = search(db, fts_query(terms), thinker_ids=tids, limit=fts_n)["results"]
    fts_rank = {(r["work_id"], r["page"]): i for i, r in enumerate(fts)}

    # embedding similarity over page chunks (vectors are computed lazily and stored)
    base = (select(TextChunk.id, TextChunk.work_id, TextChunk.page, TextChunk.text)
            .join(Work, Work.id == TextChunk.work_id).where(Work.thinker_id.in_(tids)))
    rows = db.execute(base).all()
    if len(rows) > EMBED_ALL_CAP:
        rows = [r for r in rows if (r[1], r[2]) in fts_rank]
    emb_rank: dict[tuple[int, int], int] = {}
    if rows:
        vecs = embed.ensure(db, "chunk", [(r[0], r[3]) for r in rows])
        by_chunk = {r[0]: (r[1], r[2]) for r in rows}
        for i, (cid, sim) in enumerate(embed.rank(embed.query_vec(query), vecs, k=fts_n)):
            if sim >= (0.45 if embed.info()["semantic"] else 0.12):  # below this it is noise, not similarity
                emb_rank[by_chunk[cid]] = i

    fused: dict[tuple[int, int], float] = {}
    for ranks in (fts_rank, emb_rank):
        for key, i in ranks.items():
            fused[key] = fused.get(key, 0.0) + 1.0 / (60 + i)
    if not fused:
        return []
    order = sorted(fused, key=lambda k: -fused[k])[:limit]
    top = fused[order[0]]
    works = {w.id: w for w in db.scalars(select(Work).where(Work.id.in_({k[0] for k in order})))}
    names = {t.id: t.name for t in db.scalars(select(Thinker).where(Thinker.id.in_({w.thinker_id for w in works.values()})))}
    out = []
    for wid, pg in order:
        ch = db.scalar(select(TextChunk).where(TextChunk.work_id == wid, TextChunk.page == pg))
        w = works.get(wid)
        if not ch or not w:
            continue
        via = [n for n, rk in (("text search", fts_rank), ("similarity", emb_rank)) if (wid, pg) in rk]
        out.append({"work_id": wid, "title": w.title, "year": w.year, "kind": w.kind, "thinker_id": w.thinker_id,
                    "thinker": names.get(w.thinker_id, ""), "page": pg, "printed_page": ch.printed_page,
                    "text": ch.text, "score": round(fused[(wid, pg)] / top, 3), "via": via})
    return out
