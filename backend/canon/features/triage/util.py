"""Small shared helpers: paper references, title normalisation, paper metadata for rows and collections."""
from __future__ import annotations

import json
import re
import unicodedata

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models import Thinker, Work
from .models import ExternalPaper

# A paper is either a held text ("h12": works.id 12) or a harvested outside paper ("x5": external_papers.id 5).


def make_ref(held: bool, pid: int) -> str:
    return f"{'h' if held else 'x'}{pid}"


def parse_ref(ref: str) -> tuple[bool, int] | None:
    m = re.fullmatch(r"([hx])(\d+)", ref or "")
    return (m.group(1) == "h", int(m.group(2))) if m else None


def norm_title(t: str | None) -> str:
    """Lower-case, accents and punctuation removed, cut at 60 characters (the same shape as CitedWork.key)."""
    s = unicodedata.normalize("NFKD", t or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()[:60].strip()


def loads(s: str | None, default):
    try:
        return json.loads(s) if s else default
    except ValueError:
        return default


def paper_meta(db: Session, refs: list[str]) -> dict[str, dict]:
    """Display data for papers: title, authors, year, venue, doi, whether the text is held."""
    parsed = [p for p in map(parse_ref, refs) if p]
    held_ids = [i for h, i in parsed if h]
    ext_ids = [i for h, i in parsed if not h]
    out: dict[str, dict] = {}
    if held_ids:
        for w, t in db.execute(select(Work, Thinker).join(Thinker, Thinker.id == Work.thinker_id)
                               .where(Work.id.in_(held_ids))):
            out[make_ref(True, w.id)] = {"ref": make_ref(True, w.id), "title": w.title, "authors": [t.name],
                                         "year": w.year, "venue": None, "doi": None, "language": None,
                                         "in_db": True, "work_id": w.id, "thinker_id": t.id, "author_person_id": t.person_id}
    if ext_ids:
        for p in db.scalars(select(ExternalPaper).where(ExternalPaper.id.in_(ext_ids))):
            out[make_ref(False, p.id)] = {"ref": make_ref(False, p.id), "title": p.title, "authors": loads(p.authors, []),
                                          "year": p.year, "venue": p.venue, "doi": p.doi, "language": p.language,
                                          "in_db": False, "paper_id": p.id, "oa_url": p.oa_url}
    return out


def upsert_paper(db: Session, w) -> tuple[ExternalPaper, bool]:
    """Store an ExtWork as an ExternalPaper (matched by OpenAlex id, then DOI). Returns (row, created)."""
    oa = w.ids.get("openalex") or (w.id if w.source == "openalex" else None)
    p = None
    if oa:
        p = db.scalar(select(ExternalPaper).where(ExternalPaper.openalex_id == oa))
    if p is None and w.doi:
        p = db.scalar(select(ExternalPaper).where(ExternalPaper.doi == w.doi).limit(1))
    created = p is None
    if created:
        p = ExternalPaper(openalex_id=oa, doi=w.doi, title=(w.title or "Untitled")[:500])
        db.add(p)
    p.authors = json.dumps(list(w.authors or [])[:40])
    p.year = w.year or p.year
    p.venue = (w.venue or p.venue or None)
    p.abstract = w.abstract or p.abstract
    p.cited_by_count = w.cited_by_count or p.cited_by_count or 0
    p.oa_url = w.oa_url or p.oa_url
    if p.openalex_id is None and oa:
        p.openalex_id = oa
    if p.doi is None and w.doi:
        p.doi = w.doi
    db.flush()
    return p, created
