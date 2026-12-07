"""FastAPI app: corpus, universe, ledger, search, extraction. See docs/API.md."""
from __future__ import annotations

import os
from contextlib import asynccontextmanager
from collections import Counter, defaultdict
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from . import db as dbmod
from . import demo
from .llm import get_provider
from .models import (AIRun, CitationEvent, CitedWork, ExtractionRun, Person, PersonVariant, ReferenceEntry,
                     TextChunk, Thinker, Work)
from .search import search as run_search
from .store import KINDS, Resolver, add_work, extract_work, get_thinker, ingest_folder, new_report, resolve_work
from .names import parse_name

REPO = Path(__file__).resolve().parents[2]
PKG = Path(__file__).resolve().parent  # an installed wheel carries the web app and the sample corpus inside the package
SAMPLE = Path(os.environ.get("CANON_SAMPLE_CORPUS") or next(
    (p for p in (REPO / "sample_corpus", PKG / "sample_corpus") if p.is_dir()), REPO / "sample_corpus"))
DIST = Path(os.environ.get("CANON_FRONTEND_DIST") or next(
    (p for p in (REPO / "frontend" / "dist", PKG / "web") if (p / "index.html").is_file()), REPO / "frontend" / "dist"))
LOCATIONS = ("in_text", "footnote", "endnote", "reference_list")
FORMS = ("explicit", "parenthetical", "not_named")

@asynccontextmanager
async def lifespan(_app):
    dbmod.init_db()
    yield


app = FastAPI(title="Canon Research", version="0.2.0", lifespan=lifespan)


app.middleware("http")(demo.demo_middleware)
from .features.collab.auth import middleware as _auth_middleware  # noqa: E402  (no-op unless multi-user mode is on)

app.middleware("http")(_auth_middleware)

from .deps import get_db  # noqa: E402
from .features.projects import Project, add_thinkers, current_project, thinker_ids  # noqa: E402
from .routes import all_routers  # noqa: E402

for _r in all_routers():
    app.include_router(_r)


# ---------------------------------------------------------------- helpers

class Filters:
    def __init__(filt, min_events: int = 1, top: int = 60, year_from: Optional[int] = None, year_to: Optional[int] = None,
                 kinds: Optional[str] = None, locations: Optional[str] = None, forms: Optional[str] = None,
                 self: bool = False, rank: str = "events"):
        filt.min_events, filt.top, filt.year_from, filt.year_to = max(1, min_events), max(1, min(top, 2000)), year_from, year_to
        filt.kinds = _csv(kinds, KINDS)
        filt.locations = _csv(locations, LOCATIONS)
        filt.forms = _csv(forms, FORMS)
        filt.self_cites = self
        filt.rank = rank if rank in ("events", "texts") else "events"


def _csv(v, allowed):
    if not v:
        return None
    vals = [x.strip() for x in v.split(",") if x.strip() in allowed]
    return vals or None


def event_query(thinker: Thinker, f: Filters):
    q = (select(CitationEvent, Work).join(Work, Work.id == CitationEvent.work_id)
         .where(Work.thinker_id == thinker.id, CitationEvent.status != "rejected", CitationEvent.person_id.is_not(None)))
    if f.year_from:
        q = q.where(Work.year >= f.year_from)
    if f.year_to:
        q = q.where(Work.year <= f.year_to)
    if f.kinds:
        q = q.where(Work.kind.in_(f.kinds))
    if f.locations:
        q = q.where(CitationEvent.location.in_(f.locations))
    if f.forms:
        q = q.where(CitationEvent.form.in_(f.forms))
    if not f.self_cites:
        q = q.where(CitationEvent.person_id != thinker.person_id)
    return q


def thinker_or_404(db: Session, tid: int) -> Thinker:
    t = db.get(Thinker, tid)
    if not t:
        raise HTTPException(404, "thinker not found")
    return t


def surname(name: str) -> str:
    return name.split(",")[0].strip()


# ---------------------------------------------------------------- corpus

@app.get("/api/health")
def health():
    if demo.is_demo():
        return {"ok": True, "db": dbmod.dialect(), "llm": {"provider": "none", "model": None, "bulk_model": None}}
    p = get_provider()
    return {"ok": True, "db": dbmod.dialect(), "llm": {"provider": p.name, "model": p.model, "bulk_model": p.bulk_model}}


@app.get("/api/meta")
def meta():
    return {"demo": demo.is_demo()}


@app.get("/api/ai/status")
def ai_status():
    """Which AI provider and embedding model are active, and whether AI steps cost money."""
    from . import ai, embed

    return {**ai.status(), "embeddings": embed.info()}


def _attach(db: Session, project: Project, report: dict) -> dict:
    """Ingested thinkers join the project the upload was made in."""
    tids = report.pop("thinker_ids", [])
    add_thinkers(db, project.id, tids)
    db.commit()
    from .features import hooks

    for _name, fn in hooks("on_thinkers_ingested"):  # e.g. rule-based engagement, so new texts open fully assessed
        try:
            fn(db, project.id, tids)
            db.commit()
        except Exception:  # a feature's follow-up must never fail the upload
            db.rollback()
    return report


@app.post("/api/ingest/sample")
def ingest_sample(project: Project = Depends(current_project), db: Session = Depends(get_db)):
    if not SAMPLE.is_dir():
        raise HTTPException(404, f"sample corpus not found at {SAMPLE}")
    return _attach(db, project, ingest_folder(db, SAMPLE))


class FolderIn(BaseModel):
    path: str


@app.post("/api/ingest/folder")
def ingest_path(body: FolderIn, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    return _attach(db, project, ingest_folder(db, Path(body.path)))


@app.post("/api/ingest/upload")
async def ingest_upload(thinker: str = Form(...), files: list[UploadFile] = File(...), title: Optional[str] = Form(None),
                        year: Optional[int] = Form(None), kind: Optional[str] = Form(None),
                        project: Project = Depends(current_project), db: Session = Depends(get_db)):
    if not parse_name(thinker):
        raise HTTPException(400, "thinker should look like 'Surname, Given'")
    report = new_report()
    t = get_thinker(db, thinker)
    report["thinkers"] = 1
    single = len(files) == 1
    for uf in files:
        data = await uf.read()
        meta = {"title": title, "year": year, "kind": kind} if single else {"kind": kind}
        add_work(db, t, uf.filename or "upload.txt", data, meta, report)
    db.add(ExtractionRun(thinker_id=t.id, method="rules", events=report["events"]))
    db.commit()
    report["thinker_ids"] = [t.id]
    return _attach(db, project, report)


@app.get("/api/thinkers")
def thinkers(all: bool = False, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    """Thinkers in the current project (all=true: every thinker held in this install)."""
    out = []
    q = select(Thinker).order_by(Thinker.name)
    if not all:
        q = q.where(Thinker.id.in_(thinker_ids(db, project.id)))
    for t in db.scalars(q):
        works = db.execute(select(func.count(), func.min(Work.year), func.max(Work.year)).where(Work.thinker_id == t.id)).one()
        ev = db.execute(select(func.count(), func.count(func.distinct(CitationEvent.person_id)))
                        .join(Work, Work.id == CitationEvent.work_id)
                        .where(Work.thinker_id == t.id, CitationEvent.status != "rejected")).one()
        out.append({"id": t.id, "name": t.name, "works": works[0], "events": ev[0], "persons": ev[1],
                    "year_from": works[1], "year_to": works[2]})
    return out


@app.get("/api/thinkers/{tid}")
def thinker_stats(tid: int, db: Session = Depends(get_db)):
    t = thinker_or_404(db, tid)
    works = db.scalars(select(Work).where(Work.thinker_id == t.id)).all()
    wids = [w.id for w in works]
    evs = db.scalars(select(CitationEvent).where(CitationEvent.work_id.in_(wids), CitationEvent.status != "rejected")).all() if wids else []
    refs = db.scalar(select(func.count()).where(ReferenceEntry.work_id.in_(wids))) if wids else 0
    run = db.scalar(select(ExtractionRun).where(ExtractionRun.thinker_id == t.id).order_by(ExtractionRun.id.desc()))
    years = [w.year for w in works if w.year]
    return {
        "id": t.id, "name": t.name, "works": len(works), "pages": sum(w.pages for w in works),
        "events": len(evs), "persons": len({e.person_id for e in evs if e.person_id}), "references": refs,
        "unresolved": sum(1 for e in evs if not e.person_id),
        "low_confidence": sum(1 for e in evs if e.confidence < 0.6 and e.status == "auto"),
        "self_citations": sum(1 for e in evs if e.person_id == t.person_id),
        "year_from": min(years) if years else None, "year_to": max(years) if years else None,
        "kinds": dict(Counter(w.kind for w in works)),
        "locations": dict(Counter(e.location for e in evs)), "forms": dict(Counter(e.form for e in evs)),
        "last_extraction": {"at": run.at.isoformat(), "method": run.method, "cost_usd": run.cost_usd} if run else None,
    }


@app.get("/api/thinkers/{tid}/works")
def thinker_works(tid: int, db: Session = Depends(get_db)):
    t = thinker_or_404(db, tid)
    out = []
    for w in db.scalars(select(Work).where(Work.thinker_id == t.id).order_by(Work.year, Work.title)):
        ev = db.execute(select(func.count(), func.count(func.distinct(CitationEvent.person_id)))
                        .where(CitationEvent.work_id == w.id, CitationEvent.status != "rejected")).one()
        out.append({"id": w.id, "title": w.title, "year": w.year, "kind": w.kind, "filename": w.filename,
                    "pages": w.pages, "events": ev[0], "persons": ev[1]})
    return out


@app.get("/api/works/{wid}")
def work(wid: int, db: Session = Depends(get_db)):
    w = db.get(Work, wid)
    if not w:
        raise HTTPException(404, "work not found")
    return {"id": w.id, "thinker_id": w.thinker_id, "thinker": w.thinker.name, "title": w.title, "year": w.year,
            "kind": w.kind, "filename": w.filename, "pages": w.pages}


@app.get("/api/works/{wid}/pages/{n}")
def work_page(wid: int, n: int, db: Session = Depends(get_db)):
    c = db.scalar(select(TextChunk).where(TextChunk.work_id == wid, TextChunk.page == n))
    if not c:
        raise HTTPException(404, "page not found")
    return {"work_id": wid, "page": n, "printed_page": c.printed_page, "text": c.text}


@app.delete("/api/works/{wid}")
def delete_work(wid: int, db: Session = Depends(get_db)):
    from .search import unindex_work

    w = db.get(Work, wid)
    if not w:
        raise HTTPException(404, "work not found")
    unindex_work(db, wid)
    db.delete(w)
    db.commit()
    return {"ok": True}


# ---------------------------------------------------------------- universe & ledger

@app.get("/api/thinkers/{tid}/universe")
def universe(tid: int, f: Filters = Depends(), db: Session = Depends(get_db)):
    t = thinker_or_404(db, tid)
    rows = db.execute(event_query(t, f)).all()
    per: dict[int, dict] = defaultdict(lambda: {"events": 0, "texts": set(), "years": [], "works": set(),
                                                "locations": Counter(), "forms": Counter()})
    for e, w in rows:
        p = per[e.person_id]
        p["events"] += 1
        p["texts"].add(w.id)
        if w.year:
            p["years"].append(w.year)
        if e.cited_work_id:
            p["works"].add(e.cited_work_id)
        p["locations"][e.location] += 1
        p["forms"][e.form] += 1
    eligible = {pid: d for pid, d in per.items() if d["events"] >= f.min_events}
    key = (lambda kv: (len(kv[1]["texts"]), kv[1]["events"])) if f.rank == "texts" else (lambda kv: (kv[1]["events"], len(kv[1]["texts"])))
    chosen = sorted(eligible.items(), key=key, reverse=True)[: f.top]
    names = {p.id: p.name for p in db.scalars(select(Person).where(Person.id.in_([pid for pid, _ in chosen])))} if chosen else {}
    n_texts = db.scalar(select(func.count()).where(Work.thinker_id == t.id))
    return {
        "thinker": {"id": t.id, "name": t.name, "texts": n_texts},
        "totals": {"persons": len(per), "eligible": len(eligible), "events": sum(d["events"] for d in per.values()),
                   "shown": len(chosen)},
        "persons": [{"id": pid, "name": names.get(pid, "?"), "events": d["events"], "texts": len(d["texts"]),
                     "first_year": min(d["years"]) if d["years"] else None,
                     "last_year": max(d["years"]) if d["years"] else None,
                     "works_cited": len(d["works"]), "deepest": "not_assessed",
                     "locations": dict(d["locations"]), "forms": dict(d["forms"])} for pid, d in chosen],
    }


@app.get("/api/thinkers/{tid}/ledger/{pid}")
def ledger(tid: int, pid: int, f: Filters = Depends(), db: Session = Depends(get_db)):
    t = thinker_or_404(db, tid)
    person = db.get(Person, pid)
    if not person:
        raise HTTPException(404, "person not found")
    f.self_cites = True  # asking for a person's ledger directly always shows it
    rows = db.execute(event_query(t, f).where(CitationEvent.person_id == pid)
                      .order_by(Work.year, Work.id, CitationEvent.page, CitationEvent.id)).all()
    cited: dict[int, dict] = {}
    texts: dict[int, dict] = {}
    unattributed = 0
    for e, w in rows:
        if e.cited_work_id:
            cw = cited.setdefault(e.cited_work_id, {"id": e.cited_work_id, "events": 0, "texts": set()})
            cw["events"] += 1
            cw["texts"].add(w.id)
        else:
            unattributed += 1
        tx = texts.setdefault(w.id, {"work_id": w.id, "title": w.title, "year": w.year, "kind": w.kind, "events": []})
        printed = db.scalar(select(TextChunk.printed_page).where(TextChunk.work_id == w.id, TextChunk.page == e.page))
        tx["events"].append({"id": e.id, "page": e.page, "printed_page": printed, "location": e.location, "form": e.form,
                             "marker": e.marker, "snippet": e.snippet, "note_text": e.note_text,
                             "confidence": round(e.confidence, 2), "method": e.method,
                             "cited_work_id": e.cited_work_id, "status": e.status})
    cws = {c.id: c for c in db.scalars(select(CitedWork).where(CitedWork.id.in_(list(cited))))} if cited else {}
    cited_list = []
    for cid, d in cited.items():
        cw = cws[cid]
        cited_list.append({"id": cid, "title": cw.title or f"Untitled work ({cw.year})",
                           "year": cw.year, "events": d["events"], "texts": len(d["texts"]), "engagement": "not_assessed"})
    cited_list.sort(key=lambda c: (-c["events"], -c["texts"]))
    variants = [v.variant for v in db.scalars(select(PersonVariant).where(PersonVariant.person_id == pid))]
    events = [e for e, _ in rows]
    return {
        "thinker": {"id": t.id, "name": t.name},
        "person": {"id": person.id, "name": person.name, "variants": variants},
        "events": len(events), "places": len({(e.work_id, e.page) for e in events}), "texts": len(texts),
        "locations": dict(Counter(e.location for e in events)), "forms": dict(Counter(e.form for e in events)),
        "cited_works": cited_list, "unattributed_events": unattributed,
        "citing_texts": sorted(texts.values(), key=lambda x: (x["year"] or 0, x["title"])),
    }


class EventPatch(BaseModel):
    status: Optional[str] = None
    person_name: Optional[str] = None
    location: Optional[str] = None
    form: Optional[str] = None


@app.patch("/api/events/{eid}")
def patch_event(eid: int, body: EventPatch, db: Session = Depends(get_db)):
    e = db.get(CitationEvent, eid)
    if not e:
        raise HTTPException(404, "event not found")
    if body.status:
        if body.status not in ("confirmed", "rejected", "auto"):
            raise HTTPException(400, "status must be confirmed, rejected or auto")
        e.status = body.status
        if body.status == "confirmed":
            e.confidence = 1.0
    if body.location:
        if body.location not in LOCATIONS:
            raise HTTPException(400, "bad location")
        e.location, e.status = body.location, "corrected"
    if body.form:
        if body.form not in FORMS:
            raise HTTPException(400, "bad form")
        e.form, e.status = body.form, "corrected"
    if body.person_name:
        p = parse_name(body.person_name)
        if not p:
            raise HTTPException(400, "person_name should look like 'Surname, Given'")
        person = Resolver(db).get_or_create(*p)
        old = db.get(CitedWork, e.cited_work_id) if e.cited_work_id else None
        e.person_id = person.id
        e.cited_work_id = None
        if old:
            cw = resolve_work(db, person, old.title or None, old.year)
            e.cited_work_id = cw.id if cw else None
        e.status, e.confidence = "corrected", 1.0
    db.commit()
    printed = db.scalar(select(TextChunk.printed_page).where(TextChunk.work_id == e.work_id, TextChunk.page == e.page))
    return {"id": e.id, "page": e.page, "printed_page": printed, "location": e.location, "form": e.form,
            "marker": e.marker, "snippet": e.snippet, "note_text": e.note_text, "confidence": round(e.confidence, 2),
            "method": e.method, "cited_work_id": e.cited_work_id, "status": e.status, "person_id": e.person_id}


# ---------------------------------------------------------------- search & extraction

@app.get("/api/search")
def search(q: str = "", thinker_id: Optional[int] = None, kind: Optional[str] = None,
           limit: int = Query(50, le=500), project: Project = Depends(current_project), db: Session = Depends(get_db)):
    return run_search(db, q, thinker_id, kind, limit, thinker_ids=thinker_ids(db, project.id))


class ExtractIn(BaseModel):
    use_llm: bool = False


@app.post("/api/thinkers/{tid}/extract")
def re_extract(tid: int, body: ExtractIn, db: Session = Depends(get_db)):
    t = thinker_or_404(db, tid)
    prov = get_provider()
    if body.use_llm and not prov.available():
        raise HTTPException(400, "no LLM provider configured (set ANTHROPIC_API_KEY)")
    total, calls, cost = 0, 0, 0.0
    works = db.scalars(select(Work).where(Work.thinker_id == t.id)).all()
    for w in works:
        total += extract_work(db, w)
        if body.use_llm:
            from .verify import verify_work

            db.execute(delete(CitationEvent).where(CitationEvent.work_id == w.id, CitationEvent.method == "llm",
                                                   CitationEvent.status == "auto"))
            r = verify_work(db, w)
            calls, cost, total = calls + r["llm_calls"], cost + r["cost_usd"], total + r["added"]
    method = "rules+llm" if body.use_llm else "rules"
    db.add(ExtractionRun(thinker_id=t.id, method=method, events=total, cost_usd=round(cost, 4)))
    db.commit()
    return {"events": total, "llm_calls": calls, "cost_usd": round(cost, 4), "method": method}


@app.get("/api/ai/runs")
def ai_runs(db: Session = Depends(get_db)):
    return [{"id": r.id, "at": r.at.isoformat(), "provider": r.provider, "model": r.model, "purpose": r.purpose,
             "input_tokens": r.input_tokens, "output_tokens": r.output_tokens, "cost_usd": r.cost_usd,
             "work_id": r.work_id} for r in db.scalars(select(AIRun).order_by(AIRun.id.desc()).limit(500))]


# ---------------------------------------------------------------- frontend

if DIST.is_dir():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        target = (DIST / path).resolve()
        if path and target.is_file() and DIST.resolve() in target.parents:
            return FileResponse(target)
        return FileResponse(DIST / "index.html")
