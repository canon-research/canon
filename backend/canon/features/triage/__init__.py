"""Secondary literature / research triage (DESIGN.md §3.6).

Rank outside papers by how many works of a chosen set of entities they cite, view them as a list or a coverage matrix,
re-rank them against a research question, keep them in collections, harvest them into the corpus, and watch for new
papers. Two tiers: held texts (the corpus) and a locally stored citation graph harvested from OpenAlex.
"""
from __future__ import annotations

import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models import Person, Thinker, Work
from . import engine, jobs, relevance, watches  # noqa: F401
from .models import (CollectionPaper, ExternalPaper, HarvestJob, KnownWork, PaperCite, PaperCollection,  # noqa: F401
                     TriageRun, Watch)
from .routes import add_to_collection, collection_detail, make_run, new_collection, router, RunIn  # noqa: F401
from .util import loads, make_ref, paper_meta, parse_ref

DEMO_QUESTION = "How did states use credit and fiscal capacity to shape land and credit markets?"


# ---------------------------------------------------------------- export / import

def _entity_ref(db: Session, spec: dict, refs) -> dict | None:
    if spec["kind"] == "person":
        key = refs.person(spec["id"])
        return {"kind": "person", "person": key, "label": spec.get("label")} if key else None
    if spec["kind"] == "topic":
        c = db.get(PaperCollection, spec["id"])
        return {"kind": "topic", "name": c.name} if c else None
    return None  # schools have no portable key yet; their runs are not exported


def _paper_ref_out(db: Session, ref: str, refs) -> dict | None:
    p = parse_ref(ref)
    if not p:
        return None
    if p[0]:
        sha = refs.work(p[1])
        return {"held": sha} if sha else None
    x = db.get(ExternalPaper, p[1])
    return {"external": {"openalex_id": x.openalex_id, "doi": x.doi, "title": x.title, "authors": loads(x.authors, []),
                         "year": x.year, "venue": x.venue}} if x else None


def export_project(db: Session, project_id: int) -> dict:
    from ...portable import Refs

    refs = Refs(db)
    runs = []
    for r in db.scalars(select(TriageRun).where(TriageRun.project_id == project_id).order_by(TriageRun.id)):
        p = loads(r.params, {})
        ents = [_entity_ref(db, e, refs) for e in p.get("entities", [])]
        if all(ents):
            runs.append({"name": r.name, "entities": ents, "min_entities": p.get("min_entities", 2), "mode": p.get("mode", "all"),
                         "question": loads(r.relevance, {}).get("question")})
    colls = []
    for c in db.scalars(select(PaperCollection).where(PaperCollection.project_id == project_id).order_by(PaperCollection.id)):
        items = []
        for i in db.scalars(select(CollectionPaper).where(CollectionPaper.collection_id == c.id).order_by(CollectionPaper.id)):
            ref = _paper_ref_out(db, i.ref, refs)
            if ref:
                items.append({**ref, "note": i.note})
        colls.append({"name": c.name, "description": c.description, "papers": items})
    ws = [{"person": refs.person(w.person_id), "schedule": w.schedule, "new_count": w.new_count,
           "last_checked": w.last_checked.isoformat() if w.last_checked else None}
          for w in db.scalars(select(Watch).where(Watch.project_id == project_id, Watch.person_id.is_not(None)))]
    return {"runs": runs, "collections": colls, "watches": [w for w in ws if w["person"]]}


def import_project(db: Session, project_id: int, data: dict, ctx) -> None:
    from datetime import datetime

    from ...integrations.base import ExtWork
    from ..projects import Project
    from .util import upsert_paper

    project = db.get(Project, project_id)
    for c in data.get("collections", []):
        coll = new_collection(db, project, c["name"], c.get("description", ""))
        refs = []
        for it in c.get("papers", []):
            if it.get("held"):
                wid = ctx.work(it["held"])
                if wid:
                    refs.append(make_ref(True, wid))
                else:
                    ctx.warnings.append(f"collection {c['name']}: a held text is not in this install and was skipped")
            elif it.get("external"):
                x = it["external"]
                paper, _ = upsert_paper(db, ExtWork(title=x["title"], source="openalex", id=x.get("openalex_id"), doi=x.get("doi"),
                                                    authors=x.get("authors", []), year=x.get("year"), venue=x.get("venue")))
                refs.append(make_ref(False, paper.id))
        add_to_collection(db, coll, refs)
    for w in data.get("watches", []):
        pid = ctx.person(w["person"])
        if pid and not db.scalar(select(Watch).where(Watch.project_id == project_id, Watch.person_id == pid)):
            lc = datetime.fromisoformat(w["last_checked"]) if w.get("last_checked") else None
            db.add(Watch(project_id=project_id, person_id=pid, schedule=w.get("schedule", "monthly"),
                         new_count=w.get("new_count", 0), last_checked=lc))
    db.flush()
    for r in data.get("runs", []):
        specs = []
        for e in r["entities"]:
            if e["kind"] == "person":
                pid = ctx.person(e["person"])
                if pid:
                    specs.append({"kind": "person", "id": pid})
            else:
                c = db.scalar(select(PaperCollection).where(PaperCollection.project_id == project_id, PaperCollection.name == e["name"]))
                if c:
                    specs.append({"kind": "topic", "id": c.id})
        if len(specs) != len(r["entities"]):
            ctx.warnings.append(f"triage run {r.get('name')}: an entity could not be restored, so the run was skipped")
            continue
        run = make_run(db, project, RunIn(entities=specs, min_entities=r.get("min_entities", 2), mode=r.get("mode", "all"),
                                          name=r.get("name", "")))
        if r.get("question"):
            rows = loads(run.results, {}).get("papers", [])[:500]
            if rows:
                run.relevance = json.dumps({"question": r["question"], "scores": relevance.similarity(db, r["question"], rows),
                                            "judgments": {}, "threshold": 0.2, "judged": 0, "relevant": 0, "scored": len(rows),
                                            "ai": {"method": "heuristic", "provider": "none", "model": None, "cost_usd": 0,
                                                   "note": "ranked by text similarity to the question"}})


# ---------------------------------------------------------------- demo

def seed_demo(db: Session, project_id: int) -> None:
    """A saved run over the four sample thinkers (held texts only), a reading list, and one watch. No network, no AI."""
    from ..projects import Project

    project = db.get(Project, project_id)
    people = [t.person_id for t in db.scalars(select(Thinker).order_by(Thinker.name))]
    if len(people) < 2:
        return
    run = make_run(db, project, RunIn(entities=[{"kind": "person", "id": p} for p in people], min_entities=2, mode="all",
                                      name="The four sample thinkers: papers citing several of them"))
    rows = loads(run.results, {}).get("papers", [])
    if rows:
        scored = rows[:500]
        sims = relevance.similarity(db, DEMO_QUESTION, scored)
        top = sorted(scored, key=lambda p: -sims[p["ref"]])
        run.relevance = json.dumps({"question": DEMO_QUESTION, "scores": sims, "judgments": {}, "threshold": 0.2, "judged": 0,
                                    "relevant": sum(1 for p in scored if sims[p["ref"]] >= 0.2), "scored": len(scored),
                                    "at": run.computed_at.isoformat(),
                                    "ai": {"method": "heuristic", "provider": "none", "model": None, "cost_usd": 0,
                                           "note": "ranked by text similarity to the question"}})
        c = new_collection(db, project, "Reading list: credit and the state", "Held texts that speak most directly to the question.")
        add_to_collection(db, c, [p["ref"] for p in top[:4]])
    polanyi = db.scalar(select(Person).where(Person.surname == "Polanyi").limit(1)) or db.get(Person, people[0])
    db.add(Watch(project_id=project_id, person_id=polanyi.id, schedule="monthly"))
    db.flush()


def static_paths(db: Session, project_id: int) -> list[str]:
    paths = ["/triage/options", "/triage/runs", "/triage/collections", "/triage/watches", "/triage/jobs"]
    for r in db.scalars(select(TriageRun).where(TriageRun.project_id == project_id)):
        paths.append(f"/triage/runs/{r.id}")
        for p in loads(r.results, {}).get("papers", [])[:30]:
            paths.append(f"/triage/runs/{r.id}/papers/{p['ref']}")
    for c in db.scalars(select(PaperCollection).where(PaperCollection.project_id == project_id)):
        paths.append(f"/triage/collections/{c.id}")
    from ..projects import thinker_ids

    paths += [f"/triage/coverage/thinker/{t}" for t in thinker_ids(db, project_id)]
    return paths
