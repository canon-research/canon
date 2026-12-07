"""Ingest files into author bundles and turn extracted citations into ledger rows."""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from pathlib import Path

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from . import extract as ex
from .models import (CitationEvent, CitedWork, ExtractionRun, Person, PersonVariant, ReferenceEntry,
                     TextChunk, Thinker, Work)
from .names import compatible, display_name, first_given, fold, parse_name, person_key
from .search import index_chunks, unindex_work

KINDS = {"article", "chapter", "book", "thesis", "magazine", "interview", "podcast", "other"}
SUPPORTED = {".pdf", ".txt", ".md", ".text"}


# ---------------------------------------------------------------- persons

class Resolver:
    """Resolves parsed names to Person rows. Surname-only names prefer people named in the same text."""

    def __init__(self, db: Session):
        self.db = db
        self.local: dict[str, Person] = {}  # folded surname -> person, for the current text

    def reset_local(self):
        self.local = {}

    def get_or_create(self, surname: str, given: str) -> Person:
        key = person_key(surname, given)
        p = self.db.scalar(select(Person).where(Person.key == key))
        if p is None and given:
            p = self._compatible(surname, given)
        if p is None and not given:
            p = self.by_surname(surname)
        if p is None:
            p = Person(key=key, surname=surname, given=given, name=display_name(surname, given))
            self.db.add(p)
            self.db.flush()
            if given:  # absorb an earlier surname-only placeholder
                self._merge_placeholder(p)
        elif given and len(first_given(given)) > len(first_given(p.given)):
            # 'Smith, A.' -> 'Smith, Adam' once the full name is seen
            p.given, p.name, p.key = given, display_name(surname, given), key
        variant = display_name(surname, given)
        seen = self.db.info.setdefault("variants", set())
        if given and variant != p.name and (p.id, variant) not in seen:
            seen.add((p.id, variant))
            if not self.db.scalar(select(PersonVariant).where(
                    PersonVariant.person_id == p.id, PersonVariant.variant == variant)):
                self.db.add(PersonVariant(person_id=p.id, variant=variant))
        if given:
            self.local[fold(surname)] = p
        return p

    def _compatible(self, surname: str, given: str) -> Person | None:
        """'Smith, A.' matches a unique 'Smith, Adam' (and vice versa); 'Smith, Alan' does not match 'Smith, Adam'."""
        g = first_given(given)
        rows = self.db.scalars(select(Person).where(func.lower(Person.surname) == surname.lower())).all()
        hits = [r for r in rows if compatible(g, first_given(r.given))]
        return hits[0] if len(hits) == 1 else None

    def by_surname(self, surname: str) -> Person | None:
        f = fold(surname)
        if f in self.local:
            return self.local[f]
        rows = self.db.scalars(select(Person).where(func.lower(Person.surname) == surname.lower())).all()
        named = [r for r in rows if r.given]
        if len(named) >= 1:
            # most-cited namesake wins; ties go to the oldest record
            counts = {r.id: self.db.scalar(select(func.count()).where(CitationEvent.person_id == r.id)) or 0 for r in named}
            return max(named, key=lambda r: (counts[r.id], -r.id))
        return rows[0] if rows else None

    def _merge_placeholder(self, p: Person):
        ph = self.db.scalar(select(Person).where(Person.key == person_key(p.surname, "")))
        if ph is None or ph.id == p.id:
            return
        namesakes = self.db.scalar(select(func.count()).where(
            func.lower(Person.surname) == p.surname.lower(), Person.given != ""))
        if namesakes and namesakes > 1:
            return  # ambiguous: leave the surname-only record for a human to correct
        if self.db.scalar(select(Thinker).where(Thinker.person_id == ph.id)):
            return
        for model in (CitationEvent, ReferenceEntry):
            for row in self.db.scalars(select(model).where(model.person_id == ph.id)):
                row.person_id = p.id
        for cw in self.db.scalars(select(CitedWork).where(CitedWork.person_id == ph.id)).all():
            target = self.db.scalar(select(CitedWork).where(CitedWork.person_id == p.id, CitedWork.key == cw.key))
            if target:
                for e in self.db.scalars(select(CitationEvent).where(CitationEvent.cited_work_id == cw.id)):
                    e.cited_work_id = target.id
                self.db.delete(cw)
            else:
                cw.person_id = p.id
        self.db.execute(delete(PersonVariant).where(PersonVariant.person_id == ph.id))
        self.db.flush()
        self.db.delete(ph)
        self.db.flush()


def title_key(title: str) -> str:
    t = fold(title)
    t = re.sub(r"^(the|a|an) ", "", t)
    return t[:60]


def _title_contains(longer: str, shorter: str) -> bool:
    """Whole-word containment, for short titles such as 'Wealth of Nations'. Needs at least two words."""
    if len(shorter.split()) < 2 or len(shorter) < 8:
        return False
    return re.search(rf"(?:^| ){re.escape(shorter)}(?: |$)", longer) is not None


def resolve_work(db: Session, person: Person, title: str | None, year: int | None) -> CitedWork | None:
    if title:
        key = title_key(title)
        if not key:
            return None
        cw = db.scalar(select(CitedWork).where(CitedWork.person_id == person.id, CitedWork.key == key))
        if cw is None:
            # short titles ('Wealth of Nations') match a longer one by containment
            for cand in db.scalars(select(CitedWork).where(CitedWork.person_id == person.id, CitedWork.title != "")):
                if _title_contains(cand.key, key) or _title_contains(key, cand.key):
                    if year is None or cand.year in (None, year):
                        return cand
            cw = CitedWork(person_id=person.id, key=key, title=title, year=year)
            db.add(cw)
            db.flush()
            placeholder = db.scalar(select(CitedWork).where(CitedWork.person_id == person.id, CitedWork.key == f"year:{year}"))
            if placeholder is not None:
                for e in db.scalars(select(CitationEvent).where(CitationEvent.cited_work_id == placeholder.id)):
                    e.cited_work_id = cw.id
                db.delete(placeholder)
                db.flush()
        elif cw.year is None and year:
            cw.year = year
        return cw
    if year:
        cw = db.scalar(select(CitedWork).where(CitedWork.person_id == person.id, CitedWork.year == year,
                                               CitedWork.title != "").order_by(CitedWork.id))
        if cw:
            return cw
        key = f"year:{year}"
        cw = db.scalar(select(CitedWork).where(CitedWork.person_id == person.id, CitedWork.key == key))
        if cw is None:
            cw = CitedWork(person_id=person.id, key=key, title="", year=year)
            db.add(cw)
            db.flush()
        return cw
    return None


# ---------------------------------------------------------------- reading files

def read_pages(path: Path, data: bytes | None = None) -> tuple[list[ex.Page], bool]:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        import io
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data) if data is not None else str(path))
        pages = []
        for i, pg in enumerate(reader.pages):
            text = pg.extract_text() or ""
            printed = _printed_page_number(text)
            pages.append(ex.Page(i + 1, printed, text))
        return pages, True
    raw = data if data is not None else path.read_bytes()
    text = raw.decode("utf-8", errors="replace")
    return ex.split_text_pages(text), False


def _printed_page_number(text: str) -> str | None:
    lines = [l.strip() for l in text.strip().split("\n") if l.strip()]
    for cand in (lines[:1] + lines[-1:]):
        m = re.fullmatch(r"(?:p\.?\s*)?(\d{1,4}|[ivxlc]{1,6})", cand, re.I)
        if m:
            return m.group(1)
    return None


def guess_meta(filename: str) -> dict:
    stem = Path(filename).stem
    m = re.match(r"^(\d{4})[\s_\-–.]+(.+)$", stem)
    year, title = (int(m.group(1)), m.group(2)) if m else (None, stem)
    title = re.sub(r"[-_]+", " ", title).strip()
    return {"year": year, "title": title[:1].upper() + title[1:], "kind": "article"}


# ---------------------------------------------------------------- ingest

def get_thinker(db: Session, name: str) -> Thinker:
    name = name.strip()
    t = db.scalar(select(Thinker).where(Thinker.name == name))
    if t:
        return t
    parsed = parse_name(name) or (name, "")
    person = Resolver(db).get_or_create(*parsed)
    t = Thinker(name=display_name(*parsed) if parsed[1] else name, person_id=person.id)
    existing = db.scalar(select(Thinker).where(Thinker.name == t.name))
    if existing:
        return existing
    db.add(t)
    db.flush()
    return t


def add_work(db: Session, thinker: Thinker, filename: str, data: bytes, meta: dict | None = None,
             report: dict | None = None) -> Work | None:
    report = report if report is not None else new_report()
    sha = hashlib.sha256(data).hexdigest()
    if db.scalar(select(Work).where(Work.thinker_id == thinker.id, Work.sha256 == sha)):
        report["works_skipped"] += 1
        return None
    meta = {**guess_meta(filename), **{k: v for k, v in (meta or {}).items() if v not in (None, "")}}
    kind = meta.get("kind") if meta.get("kind") in KINDS else "other"
    try:
        pages, is_pdf = read_pages(Path(filename), data)
    except Exception as e:  # unreadable file
        report["errors"].append(f"{filename}: {e}")
        return None
    if not any(p.text.strip() for p in pages):
        report["errors"].append(f"{filename}: no extractable text (scanned PDF? OCR is not in Phase 1)")
        return None
    w = Work(thinker_id=thinker.id, title=str(meta["title"])[:500], year=int(meta["year"]) if meta.get("year") else None,
             kind=kind, filename=Path(filename).name, sha256=sha, pages=len(pages))
    db.add(w)
    db.flush()
    chunks = [TextChunk(work_id=w.id, page=p.page, printed_page=p.printed, text=p.text) for p in pages]
    db.add_all(chunks)
    db.flush()
    index_chunks(db, chunks)
    report["works_added"] += 1
    report["events"] += extract_work(db, w, pages, is_pdf, pdf_bytes=data if is_pdf else None)
    return w


def _grobid_result(db: Session, w: Work, pdf_bytes: bytes | None):
    """GROBID's parse of a PDF, or None to fall back to the rules (unset, down, error, or nothing found).

    At ingest the PDF bytes are sent to GROBID. At re-extraction the bytes are gone, so only the TEI cached
    under the work's sha256 is used (no HTTP call).
    """
    try:
        from .grobid_extract import parse_tei
        from .integrations import registry

        src = registry().get("grobid")
        if src is None or not src.usable():
            return None
        tei = src.parse_pdf(pdf_bytes, w.sha256, db) if pdf_bytes is not None else src.cached_tei(w.sha256, db)
        res = parse_tei(tei) if tei else None
        return res or None
    except Exception:
        return None


def extract_work(db: Session, w: Work, pages: list[ex.Page] | None = None, is_pdf: bool | None = None,
                 pdf_bytes: bytes | None = None) -> int:
    """(Re)build the citation events and reference entries of one held text.

    PDFs go through GROBID when it is configured and answers; otherwise (and for everything else) the
    rule-based extractor runs."""
    if pages is None:
        chunks = db.scalars(select(TextChunk).where(TextChunk.work_id == w.id).order_by(TextChunk.page)).all()
        pages = [ex.Page(c.page, c.printed_page, c.text) for c in chunks]
        is_pdf = w.filename.lower().endswith(".pdf")
    # keep human decisions: remember rejected/corrected events by (page, raw) and re-apply
    kept = {e.ext_key for e in db.scalars(select(CitationEvent).where(
        CitationEvent.work_id == w.id, CitationEvent.status != "auto")) if e.ext_key}
    db.execute(delete(CitationEvent).where(CitationEvent.work_id == w.id, CitationEvent.status == "auto",
                                           CitationEvent.method.in_(("rules", "grobid"))))
    db.execute(delete(ReferenceEntry).where(ReferenceEntry.work_id == w.id))
    res = Resolver(db)
    gr = _grobid_result(db, w, pdf_bytes) if is_pdf else None
    method = "grobid" if gr else "rules"
    # pass 1: people named in full in notes/references, so surname-only cites resolve locally
    for _, raw, cites in (gr.references if gr else ex.references_of(pages, bool(is_pdf))):
        for c in cites:
            p = res.get_or_create(c.surname, c.given)
            cw = resolve_work(db, p, c.title, c.year)
            db.add(ReferenceEntry(work_id=w.id, person_id=p.id, cited_work_id=cw.id if cw else None, raw=raw))
        if not cites:
            db.add(ReferenceEntry(work_id=w.id, raw=raw))
    raw_events = gr.events if gr else ex.extract(pages, bool(is_pdf))
    for e in sorted(raw_events, key=lambda e: 0 if e.cite.given else 1):
        if e.cite.given:
            res.get_or_create(e.cite.surname, e.cite.given)
    n = 0
    seen: Counter = Counter()
    for e in raw_events:
        base = f"{e.page}|{e.location}|{e.form}|{e.raw}|{fold(e.cite.surname)}|{e.cite.year}"
        seen[base] += 1
        ext_key = hashlib.sha1(f"{base}|{seen[base]}".encode()).hexdigest()
        if ext_key in kept:
            continue
        p = res.get_or_create(e.cite.surname, e.cite.given)
        cw = resolve_work(db, p, e.cite.title, e.cite.year)
        db.add(CitationEvent(work_id=w.id, person_id=p.id, cited_work_id=cw.id if cw else None, page=e.page,
                             location=e.location, form=e.form, marker=e.marker, raw=e.raw[:2000],
                             snippet=e.snippet, note_text=e.note_text, confidence=e.confidence, method=method,
                             ext_key=ext_key))
        n += 1
    db.flush()
    return n


def new_report() -> dict:
    return {"thinkers": 0, "works_added": 0, "works_skipped": 0, "events": 0, "errors": []}


def ingest_folder(db: Session, root: Path) -> dict:
    """A corpus folder holds one sub-folder per thinker (bundle.json optional), or is itself one bundle."""
    report = new_report()
    root = root.expanduser().resolve()
    if not root.is_dir():
        report["errors"].append(f"not a folder: {root}")
        return report
    bundles = [d for d in sorted(root.iterdir()) if d.is_dir()] if not _is_bundle(root) else [root]
    for d in bundles:
        if not _is_bundle(d):
            continue
        manifest = {}
        mf = d / "bundle.json"
        if mf.exists():
            manifest = json.loads(mf.read_text())
        name = manifest.get("thinker") or _name_from_folder(d.name)
        thinker = get_thinker(db, name)
        report["thinkers"] += 1
        report.setdefault("thinker_ids", []).append(thinker.id)
        metas = {w["file"]: w for w in manifest.get("works", [])}
        before = report["events"]
        for f in sorted(d.iterdir()):
            if f.suffix.lower() not in SUPPORTED or f.name.lower() == "readme.md":
                continue
            add_work(db, thinker, f.name, f.read_bytes(), metas.get(f.name), report)
        db.flush()
        db.add(ExtractionRun(thinker_id=thinker.id, method="rules", events=report["events"] - before))
    db.commit()
    return report


def _is_bundle(d: Path) -> bool:
    return (d / "bundle.json").exists() or any(
        f.suffix.lower() in SUPPORTED and f.name.lower() != "readme.md" for f in d.iterdir() if f.is_file())


def _name_from_folder(folder: str) -> str:
    parts = [p for p in re.split(r"[-_ ]+", folder) if p]
    if len(parts) >= 2:
        return f"{parts[0].title()}, {' '.join(p.title() for p in parts[1:])}"
    return folder.title()
