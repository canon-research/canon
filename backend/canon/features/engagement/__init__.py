"""Engagement classification (DESIGN.md §3.3): how deeply a thinker engages each person (and work) they cite.

Judgments are annotations, stored directly: automatic ones (rule-based or AI, always labelled) and human overrides,
which re-runs never overwrite. Everything works with no AI provider through the rule-based classifier.
"""
from __future__ import annotations

import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models import CitationEvent, Thinker, Work
from ...portable import ImportCtx, Refs
from ..projects import Project, thinker_ids
from . import service
from .api import router  # noqa: F401  (mounted automatically)
from .models import EngagementHistory, EngagementJudgment, EngagementSchema, now

ORDER = 50
DEFAULT_QUERY = "min_events=1&top=60&rank=events&self=false"


def seed_demo(db: Session, project_id: int) -> None:
    project = db.get(Project, project_id)
    for t in db.scalars(select(Thinker).where(Thinker.id.in_(thinker_ids(db, project_id))).order_by(Thinker.id)):
        service.run_thinker(db, project, t, use_llm=False)


def static_paths(db: Session, project_id: int) -> list[str]:
    paths = ["/engagement/schemas"]
    for tid in thinker_ids(db, project_id):
        t = db.get(Thinker, tid)
        base = f"/engagement/thinkers/{tid}"
        paths += [f"{base}/overview", f"{base}/judgments", f"{base}/people", f"{base}/timeline?{DEFAULT_QUERY}"]
        rows = db.execute(select(CitationEvent.id, CitationEvent.person_id).join(Work, Work.id == CitationEvent.work_id).where(
            Work.thinker_id == tid, CitationEvent.status != "rejected", CitationEvent.person_id.is_not(None))).all()
        for pid in sorted({p for _, p in rows}):
            paths += [f"{base}/persons/{pid}", f"{base}/persons/{pid}/cited-back"]
        paths += [f"/engagement/events/{eid}/explain" for eid, pid in rows if pid != t.person_id]
    return paths


# ---------------------------------------------------------------- export / import

def export_project(db: Session, project_id: int) -> dict:
    refs = Refs(db)
    schemas = db.scalars(select(EngagementSchema).where(EngagementSchema.project_id == project_id).order_by(EngagementSchema.id)).all()
    sname = {s.id: s.name for s in schemas}
    ev = lambda ids: [r for r in (refs.event(i) for i in ids) if r]  # noqa: E731
    out = []
    for j in db.scalars(select(EngagementJudgment).where(EngagementJudgment.project_id == project_id).order_by(EngagementJudgment.id)):
        hist = db.scalars(select(EngagementHistory).where(EngagementHistory.judgment_id == j.id).order_by(EngagementHistory.id)).all()
        out.append({"schema": sname.get(j.schema_id), "thinker": refs.thinker(j.thinker_id), "person": refs.person(j.person_id),
                    "cited_work": refs.cited_work(j.cited_work_id), "depth": j.depth, "rationale": j.rationale,
                    "summary": j.summary, "relations": [{"label": r["label"], "events": ev(r.get("event_ids", []))} for r in j.relation_list()],
                    "evidence": ev(j.evidence_ids()), "located": j.located, "total": j.total, "method": j.method, "model": j.model,
                    "cost_usd": j.cost_usd, "status": j.status, "updated_at": j.updated_at.isoformat() if j.updated_at else None,
                    "history": [{"at": h.at.isoformat(), "actor": h.actor, "action": h.action,
                                 "before": json.loads(h.before or "{}"), "after": json.loads(h.after or "{}")} for h in hist]})
    return {"schemas": [{"name": s.name, "depths": s.depth_list(), "relations": s.relation_list(), "is_default": s.is_default,
                         "is_active": s.is_active} for s in schemas], "judgments": out}


def import_project(db: Session, project_id: int, data: dict, ctx: ImportCtx) -> None:
    default = service.ensure_schemas(db, project_id)
    by_name: dict[str, EngagementSchema] = {}
    for s in data.get("schemas", []):
        if s.get("is_default"):
            by_name[s["name"]] = db.scalar(select(EngagementSchema).where(
                EngagementSchema.project_id == project_id, EngagementSchema.is_default.is_(True)))
            continue
        row = EngagementSchema(project_id=project_id, name=s["name"], depths=json.dumps(s["depths"]),
                               relations=json.dumps(s["relations"]))
        db.add(row)
        db.flush()
        by_name[s["name"]] = row
    for s in data.get("schemas", []):
        if s.get("is_active") and s["name"] in by_name:
            for o in by_name.values():
                o.is_active = o is by_name[s["name"]]
    for r in data.get("judgments", []):
        schema = by_name.get(r.get("schema")) or default
        tid, pid = ctx.thinker(r.get("thinker")), ctx.person(r.get("person"))
        if not tid or not pid:
            continue
        ev = lambda refs: [i for i in (ctx.event(x) for x in refs) if i]  # noqa: E731
        j = EngagementJudgment(
            project_id=project_id, schema_id=schema.id, thinker_id=tid, person_id=pid,
            cited_work_id=ctx.cited_work(r.get("cited_work")) if r.get("cited_work") else None, depth=r.get("depth", "not_assessed"),
            relations=json.dumps([{"label": x["label"], "event_ids": ev(x.get("events", []))} for x in r.get("relations", [])]),
            rationale=r.get("rationale", ""), summary=r.get("summary", ""), evidence=json.dumps(ev(r.get("evidence", []))),
            located=r.get("located", 0), total=r.get("total", 0), method=r.get("method", "rules"), model=r.get("model", ""),
            cost_usd=r.get("cost_usd", 0.0), status=r.get("status", "auto"))
        db.add(j)
        db.flush()
        for h in r.get("history", []):
            db.add(EngagementHistory(judgment_id=j.id, actor=h.get("actor", "rules"), action=h.get("action", "created"),
                                     before=json.dumps(h.get("before", {})), after=json.dumps(h.get("after", {}))))
    db.flush()


def levels_for_thinker(db: Session, project_id: int, thinker_id: int) -> dict[int, str]:
    """{person_id: depth label} for a thinker's assessed persons (used by memos' author analysis)."""
    schema = service.ensure_schemas(db, project_id)
    depths = json.loads(schema.depths) if isinstance(schema.depths, str) else schema.depths
    return {pid: service.depth_label(depths, d) for pid, d in service.person_depths(db, project_id, thinker_id).items()
            if d not in ("not_assessed", "")}


def on_thinkers_ingested(db: Session, project_id: int, tids: list[int]) -> None:
    """New or grown thinkers get rule-based judgments right away (free; AI runs stay an explicit choice)."""
    project = db.get(Project, project_id)
    for tid in tids:
        t = db.get(Thinker, tid)
        if t is not None:
            service.run_thinker(db, project, t, use_llm=False)
