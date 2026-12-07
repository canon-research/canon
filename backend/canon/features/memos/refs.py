"""Citation tokens inside memo text, and the records behind them.

A memo cites held works as [@w12, p. 43] (work id, printed page) and cited works as [@c5]. Tokens keep the text
portable between styles: an export swaps each one for an in-text citation, or for \\cite{key} in LaTeX.
"""
from __future__ import annotations

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...exports import Record, assign_keys
from ...models import CitationEvent, CitedWork, ExternalId, Person, ReferenceEntry, Thinker, Work

TOKEN = re.compile(r"\[@([wc])(\d+)(?:,\s*p{1,2}\.?\s*([^\]]+?))?\]")


def cite_work(work_id: int, page) -> str:
    return f"[@w{work_id}, p. {page}]" if page else f"[@w{work_id}]"


def cite_cited(cw_id: int) -> str:
    return f"[@c{cw_id}]"


def tokens_in(text: str) -> list[tuple[str, int, str | None]]:
    """(kind, id, page) in order of first appearance, one per distinct (kind, id)."""
    seen, out = set(), []
    for m in TOKEN.finditer(text or ""):
        k = (m.group(1), int(m.group(2)))
        if k not in seen:
            seen.add(k)
            out.append((k[0], k[1], m.group(3)))
    return out


def infer_kind(db: Session, cw: CitedWork) -> str:
    """A cited work's kind from how the notes and reference lists print it: *Italic title* is a book, a quoted title
    an article or chapter. Falls back to "other" (which formats like an article, with a quoted title)."""
    if not cw.title:
        return "other"
    probe = cw.title[:24].lower()
    texts = list(db.scalars(select(ReferenceEntry.raw).where(ReferenceEntry.cited_work_id == cw.id).limit(3)))
    texts += [t for t in db.scalars(select(CitationEvent.note_text).where(CitationEvent.cited_work_id == cw.id,
                                                                          CitationEvent.note_text.is_not(None)).limit(3))]
    for t in texts:
        low = (t or "").lower()
        if f"*{probe}" in low or f"_{probe}" in low:
            return "book"
        if f'"{probe}' in low or f"\u201c{probe}" in low:
            return "article"
    return "other"


def records_for(db: Session, text: str) -> dict[tuple[str, int], Record]:
    """Records for every token in the text (unknown ids are skipped), with citation keys assigned."""
    recs: dict[tuple[str, int], Record] = {}
    for kind, i, _ in tokens_in(text):
        if kind == "w":
            w = db.get(Work, i)
            t = db.get(Thinker, w.thinker_id) if w else None
            if w and t:
                recs[(kind, i)] = Record(w.title, [(t.person.surname, t.person.given)], w.year, w.kind, None, "work", w.id)
        else:
            cw = db.get(CitedWork, i)
            p = db.get(Person, cw.person_id) if cw else None
            if cw and p:
                recs[(kind, i)] = Record(cw.title or "", [(p.surname, p.given)], cw.year, infer_kind(db, cw), None, "cited_work", cw.id)
    ents = {"work": [r.entity_id for r in recs.values() if r.entity == "work"],
            "cited_work": [r.entity_id for r in recs.values() if r.entity == "cited_work"]}
    dois = {}
    for ent, ids in ents.items():
        if ids:
            for e in db.scalars(select(ExternalId).where(ExternalId.entity == ent, ExternalId.source == "doi",
                                                         ExternalId.entity_id.in_(ids))):
                dois[(ent, e.entity_id)] = e.value
    for r in recs.values():
        r.doi = dois.get((r.entity, r.entity_id))
    assign_keys(list(recs.values()))
    return recs
