"""Bibliographic exports (BibTeX, RIS, CSL-JSON) and the citation-ledger CSV. Pure offline.

Two scopes: "held" (the works in a thinker's bundle, authored by the thinker) and "cited" (the works the thinker
cites, reached through their citation events, authored by the cited person, optionally one person only).
DOIs come from the `external_ids` table (source "doi") when a record has been linked.
"""
from __future__ import annotations

import csv
import io
import json
import re
import unicodedata
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import CitationEvent, CitedWork, ExternalId, Person, TextChunk, Thinker, Work

FORMATS = {
    "bibtex": ("application/x-bibtex", "bib"),
    "ris": ("application/x-research-info-systems", "ris"),
    "csljson": ("application/vnd.citationstyles.csl+json", "json"),
}
SCOPES = ("held", "cited")

# Canon work kind -> (BibTeX type, RIS type, CSL type)
KIND_MAP = {
    "article": ("article", "JOUR", "article-journal"),
    "chapter": ("incollection", "CHAP", "chapter"),
    "book": ("book", "BOOK", "book"),
    "thesis": ("phdthesis", "THES", "thesis"),
    "magazine": ("article", "MGZN", "article-magazine"),
    "interview": ("misc", "INTV", "interview"),
    "podcast": ("misc", "SOUND", "broadcast"),
    "other": ("misc", "GEN", "document"),
}
STOP = {"the", "a", "an", "on", "of", "and", "in", "to", "for", "from", "toward", "towards"}


@dataclass
class Record:
    """One bibliographic record, format-neutral."""
    title: str
    authors: list[tuple[str, str]]  # (surname, given)
    year: int | None = None
    kind: str = "other"
    doi: str | None = None
    entity: str = "work"  # work | cited_work
    entity_id: int = 0
    key: str = ""
    extra: dict = field(default_factory=dict)


# ---------------------------------------------------------------- collecting records

def _dois(db: Session, entity: str, ids: list[int]) -> dict[int, str]:
    if not ids:
        return {}
    rows = db.scalars(select(ExternalId).where(ExternalId.entity == entity, ExternalId.source == "doi",
                                               ExternalId.entity_id.in_(ids)))
    return {r.entity_id: r.value for r in rows}


def held_records(db: Session, thinker: Thinker) -> list[Record]:
    """The thinker's own held works."""
    works = db.scalars(select(Work).where(Work.thinker_id == thinker.id).order_by(Work.year, Work.title)).all()
    dois = _dois(db, "work", [w.id for w in works])
    author = (thinker.person.surname, thinker.person.given)
    return assign_keys([Record(w.title, [author], w.year, w.kind, dois.get(w.id), "work", w.id) for w in works])


def cited_records(db: Session, thinker: Thinker, person_id: int | None = None) -> list[Record]:
    """Works the thinker cites (non-rejected events with a titled cited work), by cited person."""
    q = (select(CitedWork, Person).join(Person, Person.id == CitedWork.person_id)
         .where(CitedWork.id.in_(select(CitationEvent.cited_work_id)
                                 .join(Work, Work.id == CitationEvent.work_id)
                                 .where(Work.thinker_id == thinker.id, CitationEvent.status != "rejected",
                                        CitationEvent.cited_work_id.is_not(None))),
                CitedWork.title != "")
         .order_by(Person.surname, CitedWork.year, CitedWork.title))
    if person_id:
        q = q.where(CitedWork.person_id == person_id)
    rows = db.execute(q).all()
    dois = _dois(db, "cited_work", [cw.id for cw, _ in rows])
    return assign_keys([Record(cw.title, [(p.surname, p.given)], cw.year, "other", dois.get(cw.id), "cited_work", cw.id)
                        for cw, p in rows])


def records_for(db: Session, thinker: Thinker, scope: str, person_id: int | None = None) -> list[Record]:
    if scope == "held":
        return held_records(db, thinker)
    if scope == "cited":
        return cited_records(db, thinker, person_id)
    raise ValueError(f"scope must be one of {', '.join(SCOPES)}")


# ---------------------------------------------------------------- citekeys

def _ascii(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode())


def base_key(r: Record) -> str:
    """surname + year + first significant title word: 'polanyi1944great'."""
    sur = _ascii(r.authors[0][0]).lower() if r.authors else "anon"
    words = [w for w in re.findall(r"[^\W_]+", r.title.lower()) if w not in STOP] or ["untitled"]
    return f"{sur}{r.year or 'nd'}{_ascii(words[0]).lower()}"


def assign_keys(records: list[Record]) -> list[Record]:
    """Stable keys: same base key twice gets a, b, c suffixes in record order."""
    counts: dict[str, int] = {}
    for r in records:
        counts[base_key(r)] = counts.get(base_key(r), 0) + 1
    used: dict[str, int] = {}
    for r in records:
        b = base_key(r)
        if counts[b] > 1:
            n = used.get(b, 0)
            used[b] = n + 1
            r.key = b + (chr(ord("a") + n) if n < 26 else f"z{n}")
        else:
            r.key = b
    return records


# ---------------------------------------------------------------- renderers

_BIB_ESC = {"\\": r"\textbackslash{}", "{": r"\{", "}": r"\}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#",
            "_": r"\_", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}


def bibtex_escape(s: str) -> str:
    return "".join(_BIB_ESC.get(c, c) for c in s)


def _bib_name(sur: str, giv: str) -> str:
    return f"{bibtex_escape(sur)}, {bibtex_escape(giv)}" if giv else "{" + bibtex_escape(sur) + "}"


def to_bibtex(records: list[Record]) -> str:
    out = []
    for r in records:
        fields = [("author", " and ".join(_bib_name(*a) for a in r.authors) if r.authors else ""),
                  ("title", "{" + bibtex_escape(r.title) + "}"),  # double braces: keep capitalisation
                  ("year", str(r.year) if r.year else ""), ("doi", r.doi or "")]
        body = ",\n".join(f"  {k} = {{{v}}}" for k, v in fields if v)
        out.append(f"@{KIND_MAP.get(r.kind, KIND_MAP['other'])[0]}{{{r.key},\n{body}\n}}\n")
    return "\n".join(out)


def to_ris(records: list[Record]) -> str:
    out = []
    for r in records:
        lines = [f"TY  - {KIND_MAP.get(r.kind, KIND_MAP['other'])[1]}", f"ID  - {r.key}"]
        lines += [f"AU  - {s}, {g}" if g else f"AU  - {s}" for s, g in r.authors]
        lines.append(f"TI  - {r.title}")
        if r.year:
            lines.append(f"PY  - {r.year}")
        if r.doi:
            lines.append(f"DO  - {r.doi}")
        lines.append("ER  - ")
        out.append("\r\n".join(lines) + "\r\n")
    return "\r\n".join(out)


def csl_item(r: Record) -> dict:
    d: dict = {"id": r.key, "type": KIND_MAP.get(r.kind, KIND_MAP["other"])[2], "title": r.title,
               "author": [({"family": s, "given": g} if g else {"literal": s}) for s, g in r.authors]}
    if r.year:
        d["issued"] = {"date-parts": [[r.year]]}
    if r.doi:
        d["DOI"] = r.doi
    return d


def to_csljson(records: list[Record]) -> str:
    return json.dumps([csl_item(r) for r in records], indent=2, ensure_ascii=False) + "\n"


def render(records: list[Record], fmt: str) -> str:
    if fmt == "bibtex":
        return to_bibtex(records)
    if fmt == "ris":
        return to_ris(records)
    if fmt == "csljson":
        return to_csljson(records)
    raise ValueError(f"format must be one of {', '.join(FORMATS)}")


def export_text(db: Session, thinker: Thinker, fmt: str, scope: str = "held", person_id: int | None = None) -> str:
    return render(records_for(db, thinker, scope, person_id), fmt)


# ---------------------------------------------------------------- ledger CSV

LEDGER_COLUMNS = ["person", "citing_work", "citing_year", "page", "printed_page", "location", "form", "cited_work",
                  "cited_year", "snippet", "note_text", "confidence", "status"]


def ledger_csv(db: Session, thinker: Thinker, person_id: int | None = None) -> str:
    """Every non-rejected citation event of a thinker (one person or all), one row each."""
    q = (select(CitationEvent, Work, Person, CitedWork)
         .join(Work, Work.id == CitationEvent.work_id)
         .join(Person, Person.id == CitationEvent.person_id)
         .outerjoin(CitedWork, CitedWork.id == CitationEvent.cited_work_id)
         .where(Work.thinker_id == thinker.id, CitationEvent.status != "rejected")
         .order_by(Person.surname, Person.id, Work.year, Work.id, CitationEvent.page, CitationEvent.id))
    if person_id:
        q = q.where(CitationEvent.person_id == person_id)
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(LEDGER_COLUMNS)
    printed: dict[tuple[int, int], str | None] = {}
    for e, wk, p, cw in db.execute(q).all():
        k = (wk.id, e.page)
        if k not in printed:
            printed[k] = db.scalar(select(TextChunk.printed_page).where(TextChunk.work_id == wk.id,
                                                                        TextChunk.page == e.page))
        w.writerow([p.name, wk.title, wk.year or "", e.page, printed[k] or "", e.location, e.form,
                    cw.title if cw else "", (cw.year or "") if cw else "", e.snippet, e.note_text or "",
                    round(e.confidence, 2), e.status])
    return buf.getvalue()


def filename(thinker: Thinker, what: str, ext: str) -> str:
    stem = re.sub(r"[^a-z0-9]+", "-", _ascii_words(thinker.name).lower()).strip("-") or "thinker"
    return f"{stem}-{what}.{ext}"


def _ascii_words(s: str) -> str:
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
