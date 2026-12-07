"""HTTP API of the secondary-literature feature (all under /api/triage)."""
from __future__ import annotations

import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ... import demo
from ...deps import get_db
from ...integrations import IntegrationError, Offline
from ...models import CitationEvent, Person, Thinker, Work
from .. import projects as P
from ..projects import Project, current_project, require_thinker
from ..queue import propose, register
from . import engine, jobs, relevance, watches
from .models import (CollectionPaper, ExternalPaper, HarvestJob, KnownWork, PaperCollection, TriageRun, Watch, now)
from .util import loads, paper_meta, parse_ref

router = APIRouter(prefix="/api/triage", tags=["triage"], on_startup=[lambda: _startup()])


def _startup():
    jobs.resume()
    watches.start_scheduler()


def _net(e: IntegrationError):
    raise HTTPException(503 if isinstance(e, Offline) else 502, str(e))


def _iso(d):
    return d.isoformat() if d else None


# ---------------------------------------------------------------- picker data

@router.get("/options")
def options(project: Project = Depends(current_project), db: Session = Depends(get_db)):
    """Everything the page's pickers and header need: thinkers, cited persons, collections, tier counts."""
    tids = P.thinker_ids(db, project.id)
    thinkers = []
    for t in db.scalars(select(Thinker).where(Thinker.id.in_(tids)).order_by(Thinker.name)) if tids else []:
        thinkers.append({"id": t.person_id, "thinker_id": t.id, "name": t.name,
                         "held": db.scalar(select(func.count()).select_from(Work).where(Work.thinker_id == t.id)) or 0,
                         "known": db.scalar(select(func.count()).select_from(KnownWork).where(KnownWork.person_id == t.person_id)) or 0})
    own = {t["id"] for t in thinkers}
    cited = []
    if tids:
        q = (select(Person.id, Person.name, func.count()).join(CitationEvent, CitationEvent.person_id == Person.id)
             .join(Work, Work.id == CitationEvent.work_id)
             .where(Work.thinker_id.in_(tids), CitationEvent.status != "rejected")
             .group_by(Person.id, Person.name).order_by(func.count().desc()).limit(300))
        cited = [{"id": i, "name": n, "citations": c} for i, n, c in db.execute(q) if i not in own]
    try:
        import canon.features.schools  # noqa: F401
        schools = True
    except ImportError:
        schools = False
    return {
        "thinkers": thinkers, "persons": cited, "collections": [collection_row(db, c) for c in _collections(db, project)],
        "schools_available": schools,
        "tiers": {"held_texts": db.scalar(select(func.count()).select_from(Work)) or 0,
                  "known_works": db.scalar(select(func.count()).select_from(KnownWork)) or 0,
                  "known_papers": db.scalar(select(func.count()).select_from(ExternalPaper)) or 0,
                  "watches": db.scalar(select(func.count()).select_from(Watch).where(Watch.project_id == project.id)) or 0},
        "can_harvest": not demo.is_demo(),
    }


# ---------------------------------------------------------------- runs

class RunIn(BaseModel):
    entities: list[dict] = Field(min_length=1, max_length=12)
    min_entities: int = 2
    mode: str = "all"  # all | strict
    name: str = ""


def run_summary(r: TriageRun) -> dict:
    p = loads(r.params, {})
    return {"id": r.id, "name": r.name, "entities": [e.get("label") for e in p.get("entities", [])],
            "min_entities": p.get("min_entities"), "mode": p.get("mode"), "computed_at": _iso(r.computed_at),
            "duration_ms": r.duration_ms, "paper_count": r.paper_count,
            "question": loads(r.relevance, {}).get("question")}


def make_run(db: Session, project: Project, body: RunIn, run: TriageRun | None = None) -> TriageRun:
    if body.mode not in ("all", "strict"):
        raise HTTPException(400, "mode must be all or strict")
    ents = engine.resolve_entities(db, project.id, body.entities)
    params = engine.run_params(ents, max(1, min(body.min_entities, len(ents))), body.mode)
    res, ms, ents = engine.timed_compute(db, project.id, params)
    params["entities"] = [e.spec() for e in ents]
    if run is None:
        run = TriageRun(project_id=project.id, name=body.name.strip()[:200] or " × ".join(e.label.split(",")[0] for e in ents)[:200])
        db.add(run)
    run.params, run.results = json.dumps(params), json.dumps(res)
    run.computed_at, run.duration_ms, run.paper_count = now(), ms, res["total"]
    db.flush()
    return run


def _mine(db: Session, project: Project, rid: int) -> TriageRun:
    r = db.get(TriageRun, rid)
    if not r or r.project_id != project.id:
        raise HTTPException(404, "run not found")
    return r


def run_view(r: TriageRun, show: str = "all", q: str = "", limit: int = 3000) -> dict:
    res, rel = loads(r.results, {}), loads(r.relevance, {})
    papers = res.get("papers", [])
    if show in ("in_db", "held"):
        papers = [p for p in papers if p["in_db"]]
    elif show == "external":
        papers = [p for p in papers if not p["in_db"]]
    if q.strip():
        needle = q.strip().lower()
        papers = [p for p in papers if needle in p["title"].lower() or any(needle in a.lower() for a in p["authors"])]
    scores, judg = rel.get("scores", {}), rel.get("judgments", {})
    out = []
    for p in papers[:max(1, min(limit, engine.CAP))]:
        p = dict(p)
        if p["ref"] in scores:
            p["relevance"] = scores[p["ref"]]
        if p["ref"] in judg:
            p["judgment"] = judg[p["ref"]]
        out.append(p)
    return {**run_summary(r), "params": loads(r.params, {}), "entities": res.get("entities", []),
            "histogram": res.get("histogram", []), "total": res.get("total", 0), "capped": res.get("capped", False),
            "cap": res.get("cap", engine.CAP), "matching": len(papers), "papers": out,
            "relevance": {k: v for k, v in rel.items() if k not in ("scores", "judgments")} or None}


@router.post("/runs")
def create_run(body: RunIn, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    r = make_run(db, project, body)
    db.commit()
    return run_view(r)


@router.get("/runs")
def list_runs(project: Project = Depends(current_project), db: Session = Depends(get_db)):
    return [run_summary(r) for r in db.scalars(select(TriageRun).where(TriageRun.project_id == project.id)
                                               .order_by(TriageRun.computed_at.desc(), TriageRun.id.desc()))]


@router.get("/runs/{rid}")
def get_run(rid: int, show: str = "all", q: str = "", limit: int = 3000,
            project: Project = Depends(current_project), db: Session = Depends(get_db)):
    return run_view(_mine(db, project, rid), show, q, limit)


@router.post("/runs/{rid}/recompute")
def recompute(rid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    r = _mine(db, project, rid)
    p = loads(r.params, {})
    make_run(db, project, RunIn(entities=p["entities"], min_entities=p.get("min_entities", 2), mode=p.get("mode", "all")), r)
    db.commit()
    return run_view(r)


@router.delete("/runs/{rid}")
def delete_run(rid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    db.delete(_mine(db, project, rid))
    db.commit()
    return {"deleted": rid}


@router.get("/runs/{rid}/papers/{ref}")
def paper_evidence(rid: int, ref: str, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    r = _mine(db, project, rid)
    ev = engine.evidence(db, project.id, loads(r.params, {}), ref)
    meta = paper_meta(db, [ref]).get(ref, {})
    return {**ev, "authors": meta.get("authors", []), "year": meta.get("year"), "in_db": meta.get("in_db"),
            "doi": meta.get("doi"), "venue": meta.get("venue")}


# ---------------------------------------------------------------- research question: re-rank, judge, park

class RelevanceIn(BaseModel):
    question: str
    scope: int = 500          # how many top-ranked papers are scored against the question
    judge: bool = False       # also ask an AI model to judge the best-matching papers
    judge_top: int = 20
    use_ai: bool = True
    budget_usd: float = 0.5
    threshold: float = 0.2    # rule-based: similarity at or above this counts as relevant
    park_collection_id: Optional[int] = None
    park_name: Optional[str] = None  # create a collection with this name and park into it


def apply_park(db: Session, project_id: int, payload: dict) -> dict:
    coll = db.get(PaperCollection, payload["collection_id"])
    if not coll or coll.project_id != project_id:
        raise ValueError("the collection no longer exists")
    added = add_to_collection(db, coll, payload["refs"])
    return {"added": added}


def undo_park(db: Session, project_id: int, payload: dict, info: dict):
    for ref in info.get("added", []):
        for cp in db.scalars(select(CollectionPaper).where(CollectionPaper.collection_id == payload["collection_id"],
                                                           CollectionPaper.ref == ref)):
            db.delete(cp)


register("triage.park", apply_park, undo_park, label="Park relevant papers in a collection")


@router.post("/runs/{rid}/relevance")
def rank_by_question(rid: int, body: RelevanceIn, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    q = body.question.strip()
    if not q:
        raise HTTPException(400, "write a research question first")
    r = _mine(db, project, rid)
    rows = loads(r.results, {}).get("papers", [])[:max(1, min(body.scope, 2000))]
    if not rows:
        raise HTTPException(400, "this run has no papers to score")
    sims = relevance.similarity(db, q, rows)
    judgments, meta = {}, None
    if body.judge:
        best = sorted(rows, key=lambda p: -sims.get(p["ref"], 0))[:max(1, min(body.judge_top, 100))]
        judgments, meta = relevance.judge(db, q, best, sims, body.threshold, max(0.0, body.budget_usd), body.use_ai)
    relevant = [p["ref"] for p in sorted(rows, key=lambda p: -sims.get(p["ref"], 0))
                if (judgments[p["ref"]]["relevant"] if p["ref"] in judgments else (not body.judge and sims[p["ref"]] >= body.threshold))]
    state = {"question": q, "scores": sims, "judgments": judgments, "threshold": body.threshold, "judged": len(judgments),
             "relevant": len(relevant), "scored": len(rows), "at": now().isoformat(),
             "ai": meta or {"method": "heuristic", "provider": "none", "model": None, "cost_usd": 0,
                            "note": "ranked by text similarity to the question"}}
    r.relevance = json.dumps(state)
    parked = None
    if body.park_collection_id or body.park_name:
        coll = _collection(db, project, body.park_collection_id) if body.park_collection_id else new_collection(db, project, body.park_name)
        if relevant:
            prop = propose(db, project, "triage.park", f"Park {len(relevant)} relevant papers in {coll.name}",
                           {"collection_id": coll.id, "refs": relevant, "run_id": r.id},
                           detail=f"Relevant to: {q}", source=state["ai"]["provider"] if state["ai"]["method"] == "llm" else "heuristic",
                           group="Triage: relevant papers")
            parked = {"collection_id": coll.id, "collection": coll.name, "count": len(relevant), "proposal_id": prop.id,
                      "status": prop.status}
        else:
            parked = {"collection_id": coll.id, "collection": coll.name, "count": 0, "proposal_id": None, "status": "nothing relevant"}
    db.commit()
    return {**run_view(r), "parked": parked, "ai": state["ai"]}


# ---------------------------------------------------------------- collections ("topics")

def _collections(db: Session, project: Project):
    return db.scalars(select(PaperCollection).where(PaperCollection.project_id == project.id).order_by(PaperCollection.name))


def _collection(db: Session, project: Project, cid: int) -> PaperCollection:
    c = db.get(PaperCollection, cid)
    if not c or c.project_id != project.id:
        raise HTTPException(404, "collection not found")
    return c


def new_collection(db: Session, project: Project, name: str, description: str = "") -> PaperCollection:
    name = (name or "").strip()[:200]
    if not name:
        raise HTTPException(400, "a collection needs a name")
    c = db.scalar(select(PaperCollection).where(PaperCollection.project_id == project.id, PaperCollection.name == name))
    if c is None:
        c = PaperCollection(project_id=project.id, name=name, description=description)
        db.add(c)
        db.flush()
    return c


def collection_row(db: Session, c: PaperCollection) -> dict:
    n = db.scalar(select(func.count()).select_from(CollectionPaper).where(CollectionPaper.collection_id == c.id)) or 0
    return {"id": c.id, "name": c.name, "description": c.description, "papers": n, "created_at": _iso(c.created_at)}


def add_to_collection(db: Session, c: PaperCollection, refs: list[str]) -> list[str]:
    have = set(db.scalars(select(CollectionPaper.ref).where(CollectionPaper.collection_id == c.id)))
    meta = paper_meta(db, [r for r in refs if r not in have])
    added = []
    for ref in refs:
        m = meta.get(ref)
        if m and ref not in have:
            db.add(CollectionPaper(collection_id=c.id, ref=ref, title=m["title"][:500], authors=json.dumps(m["authors"]),
                                   year=m["year"]))
            have.add(ref)
            added.append(ref)
    db.flush()
    return added


@router.get("/collections")
def list_collections(project: Project = Depends(current_project), db: Session = Depends(get_db)):
    return [collection_row(db, c) for c in _collections(db, project)]


class CollectionIn(BaseModel):
    name: str
    description: str = ""
    refs: list[str] = []


@router.post("/collections")
def create_collection(body: CollectionIn, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    c = new_collection(db, project, body.name, body.description)
    add_to_collection(db, c, body.refs)
    db.commit()
    return collection_detail(c, db)


def collection_detail(c: PaperCollection, db: Session) -> dict:
    items = db.scalars(select(CollectionPaper).where(CollectionPaper.collection_id == c.id).order_by(CollectionPaper.id))
    meta = paper_meta(db, [i.ref for i in db.scalars(select(CollectionPaper).where(CollectionPaper.collection_id == c.id))])
    return {**collection_row(db, c), "items": [
        {"ref": i.ref, "title": i.title, "authors": loads(i.authors, []), "year": i.year, "note": i.note,
         "in_db": meta.get(i.ref, {}).get("in_db", i.ref.startswith("h")), "doi": meta.get(i.ref, {}).get("doi"),
         "added_at": _iso(i.added_at)} for i in items]}


@router.get("/collections/{cid}")
def get_collection(cid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    return collection_detail(_collection(db, project, cid), db)


class CollectionPatch(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None


@router.patch("/collections/{cid}")
def patch_collection(cid: int, body: CollectionPatch, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    c = _collection(db, project, cid)
    if body.name is not None:
        if not body.name.strip():
            raise HTTPException(400, "a collection needs a name")
        c.name = body.name.strip()[:200]
    if body.description is not None:
        c.description = body.description
    db.commit()
    return collection_detail(c, db)


class RefsIn(BaseModel):
    refs: list[str]


@router.post("/collections/{cid}/papers")
def add_papers(cid: int, body: RefsIn, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    c = _collection(db, project, cid)
    bad = [r for r in body.refs if not parse_ref(r)]
    if bad:
        raise HTTPException(400, f"not a paper reference: {bad[0]}")
    added = add_to_collection(db, c, body.refs)
    db.commit()
    return {**collection_detail(c, db), "added": len(added)}


@router.delete("/collections/{cid}/papers/{ref}")
def remove_paper(cid: int, ref: str, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    c = _collection(db, project, cid)
    for cp in db.scalars(select(CollectionPaper).where(CollectionPaper.collection_id == c.id, CollectionPaper.ref == ref)):
        db.delete(cp)
    db.commit()
    return collection_detail(c, db)


@router.delete("/collections/{cid}")
def delete_collection(cid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    db.delete(_collection(db, project, cid))
    db.commit()
    return {"deleted": cid}


# ---------------------------------------------------------------- one-click harvest of a paper into the corpus

class PaperHarvestIn(BaseModel):
    thinker: str  # "Surname, Given": the bundle the text is added to


@router.post("/papers/{ref}/harvest")
def harvest_paper(ref: str, body: PaperHarvestIn, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    """Find an open-access copy of an outside paper and add it to a thinker's bundle (the existing harvest path)."""
    from ...harvest import harvest_into

    p = parse_ref(ref)
    if not p or p[0]:
        raise HTTPException(400, "only papers from outside the corpus can be harvested")
    paper = db.get(ExternalPaper, p[1])
    if not paper:
        raise HTTPException(404, "paper not found")
    try:
        jobs.ensure_online()
        try:
            rep = harvest_into(db, body.thinker, doi=paper.doi, title=paper.title, year=paper.year)
        except IntegrationError:
            if not paper.oa_url:
                raise
            rep = harvest_into(db, body.thinker, url=paper.oa_url, doi=paper.doi, title=paper.title, year=paper.year)
    except IntegrationError as e:
        _net(e)
    except ValueError as e:
        raise HTTPException(400, str(e))
    P.add_thinkers(db, project.id, [rep["thinker_id"]])
    db.commit()
    return {**rep, "ref": ref, "held_ref": f"h{rep['work_id']}" if rep.get("work_id") else None}


# ---------------------------------------------------------------- coverage and harvest jobs

def _person_of_thinker(db: Session, project: Project, tid: int) -> Person:
    return db.get(Person, require_thinker(db, project, tid).person_id)


@router.get("/coverage/thinker/{tid}")
def thinker_coverage(tid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    person = _person_of_thinker(db, project, tid)
    js = db.scalars(select(HarvestJob).where(HarvestJob.person_id == person.id, HarvestJob.project_id == project.id)
                    .order_by(HarvestJob.id.desc()).limit(5))
    w = db.scalar(select(Watch).where(Watch.project_id == project.id, Watch.person_id == person.id))
    return {"coverage": jobs.coverage(db, person), "works": jobs.known_works_out(db, person.id),
            "jobs": [jobs.job_out(j, person.name) for j in js], "watch": watches.watch_out(db, w) if w else None,
            "can_harvest": not demo.is_demo()}


class HarvestIn(BaseModel):
    max_works: int = 25


@router.post("/coverage/thinker/{tid}/harvest")
def harvest_thinker(tid: int, body: HarvestIn, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    person = _person_of_thinker(db, project, tid)
    try:
        j = jobs.queue_person(db, project.id, person.id, body.max_works)
    except IntegrationError as e:
        _net(e)
    return jobs.job_out(j, person.name)


@router.get("/jobs")
def list_jobs(status: Optional[str] = None, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    q = select(HarvestJob, Person.name).join(Person, Person.id == HarvestJob.person_id).where(HarvestJob.project_id == project.id)
    if status:
        q = q.where(HarvestJob.status.in_(status.split(",")))
    return [jobs.job_out(j, n) for j, n in db.execute(q.order_by(HarvestJob.id.desc()).limit(50))]


@router.post("/jobs/{jid}/cancel")
def cancel_job(jid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    j = db.get(HarvestJob, jid)
    if not j or j.project_id != project.id:
        raise HTTPException(404, "job not found")
    if j.status == "queued":
        j.status, j.step, j.finished_at = "cancelled", "cancelled", now()
    elif j.status == "running":
        j.cancel = True
        j.step = "cancelling"
    else:
        raise HTTPException(400, f"job is already {j.status}")
    db.commit()
    return jobs.job_out(j, db.get(Person, j.person_id).name)


# ---------------------------------------------------------------- citation watches

class WatchIn(BaseModel):
    kind: str = "thinker"  # thinker | person | school
    id: int
    schedule: str = "monthly"


def _check_schedule(s: str):
    if s not in watches.INTERVAL_DAYS:
        raise HTTPException(400, "schedule must be weekly, monthly or quarterly")


def _watch(db: Session, project: Project, wid: int) -> Watch:
    w = db.get(Watch, wid)
    if not w or w.project_id != project.id:
        raise HTTPException(404, "watch not found")
    return w


@router.get("/watches")
def list_watches(project: Project = Depends(current_project), db: Session = Depends(get_db)):
    return [watches.watch_out(db, w) for w in db.scalars(select(Watch).where(Watch.project_id == project.id).order_by(Watch.id))]


@router.post("/watches")
def create_watch(body: WatchIn, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    _check_schedule(body.schedule)
    pid = sid = None
    if body.kind == "thinker":
        pid = require_thinker(db, project, body.id).person_id
    elif body.kind == "person":
        if not db.get(Person, body.id):
            raise HTTPException(404, "person not found")
        pid = body.id
    elif body.kind == "school":
        engine.schools_cone(db, project.id, body.id, True)  # fails clearly when schools are unavailable
        sid = body.id
    else:
        raise HTTPException(400, "kind must be thinker, person or school")
    w = db.scalar(select(Watch).where(Watch.project_id == project.id, Watch.person_id == pid, Watch.school_id == sid))
    if w is None:
        w = Watch(project_id=project.id, person_id=pid, school_id=sid, schedule=body.schedule)
        db.add(w)
    else:
        w.schedule = body.schedule
    db.commit()
    return watches.watch_out(db, w)


class WatchPatch(BaseModel):
    schedule: str


@router.patch("/watches/{wid}")
def patch_watch(wid: int, body: WatchPatch, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    _check_schedule(body.schedule)
    w = _watch(db, project, wid)
    w.schedule = body.schedule
    db.commit()
    return watches.watch_out(db, w)


@router.delete("/watches/{wid}")
def delete_watch(wid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    db.delete(_watch(db, project, wid))
    db.commit()
    return {"deleted": wid}


@router.post("/watches/{wid}/check")
def check_watch(wid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    w = _watch(db, project, wid)
    try:
        res = watches.check(db, w)
    except IntegrationError as e:
        _net(e)
    return {**res, "watch": watches.watch_out(db, w)}


@router.post("/watches/{wid}/seen")
def mark_seen(wid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    w = _watch(db, project, wid)
    w.new_count = 0
    db.commit()
    return watches.watch_out(db, w)


@router.get("/watches/{wid}/papers")
def watch_papers(wid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    """The newest papers this watch has found (most recent first)."""
    w = _watch(db, project, wid)
    ids = sorted(loads(w.seen, []), reverse=True)[:50]
    meta = paper_meta(db, [f"x{i}" for i in ids])
    return [meta[f"x{i}"] for i in ids if f"x{i}" in meta]
