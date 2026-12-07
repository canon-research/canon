"""Engagement endpoints (/api/engagement/...)."""
from __future__ import annotations

import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ... import ai
from ...deps import get_db
from ...models import CitedWork, Person
from ..projects import Project, current_project, require_thinker
from . import query, rules, service
from .models import EngagementHistory, EngagementJudgment, EngagementSchema

router = APIRouter(prefix="/api/engagement", tags=["engagement"])


# ---------------------------------------------------------------- schemas

class SchemaIn(BaseModel):
    name: str
    depths: list[dict]
    relations: list[dict]


def _schema_or_404(db: Session, project: Project, sid: int) -> EngagementSchema:
    s = db.get(EngagementSchema, sid)
    if not s or s.project_id != project.id:
        raise HTTPException(404, "schema not found")
    return s


@router.get("/schemas")
def list_schemas(project: Project = Depends(current_project), db: Session = Depends(get_db)):
    service.ensure_schemas(db, project.id)
    db.commit()
    rows = db.scalars(select(EngagementSchema).where(EngagementSchema.project_id == project.id).order_by(EngagementSchema.id)).all()
    return {"active": next(s.id for s in rows if s.is_active), "schemas": [service.schema_out(s) for s in rows]}


def _fill(s: EngagementSchema, body: SchemaIn):
    try:
        s.depths, s.relations = (json.dumps(x) for x in rules.clean_schema(body.name, body.depths, body.relations))
    except ValueError as e:
        raise HTTPException(400, str(e))
    s.name = body.name.strip()[:120] or "Untitled schema"


@router.post("/schemas")
def create_schema(body: SchemaIn, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    service.ensure_schemas(db, project.id)
    s = EngagementSchema(project_id=project.id)
    _fill(s, body)
    db.add(s)
    db.commit()
    return service.schema_out(s)


@router.put("/schemas/{sid}")
def update_schema(sid: int, body: SchemaIn, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    s = _schema_or_404(db, project, sid)
    if s.is_default:
        raise HTTPException(400, "the default schema is built in; copy it to make your own")
    _fill(s, body)
    db.commit()
    return service.schema_out(s)


@router.post("/schemas/{sid}/activate")
def activate_schema(sid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    s = _schema_or_404(db, project, sid)
    for o in db.scalars(select(EngagementSchema).where(EngagementSchema.project_id == project.id)):
        o.is_active = o.id == s.id
    db.commit()
    return service.schema_out(s)


@router.delete("/schemas/{sid}")
def delete_schema(sid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    s = _schema_or_404(db, project, sid)
    if s.is_default:
        raise HTTPException(400, "the default schema cannot be deleted")
    if s.is_active:
        raise HTTPException(400, "switch to another schema before deleting the active one")
    db.delete(s)  # its judgments go with it (ON DELETE CASCADE)
    db.commit()
    return {"deleted": sid}


# ---------------------------------------------------------------- per thinker

@router.get("/thinkers/{tid}/overview")
def overview(tid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    out = service.overview(db, project, require_thinker(db, project, tid))
    db.commit()
    return out


@router.get("/thinkers/{tid}/judgments")
def judgments(tid: int, depth: Optional[str] = None, q: Optional[str] = None,
              project: Project = Depends(current_project), db: Session = Depends(get_db)):
    out = service.table(db, project, require_thinker(db, project, tid), depth, q)
    db.commit()
    return out


@router.get("/thinkers/{tid}/people")
def people(tid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    out = service.people(db, project, require_thinker(db, project, tid))
    db.commit()
    return out


@router.get("/thinkers/{tid}/persons/{pid}")
def person_detail(tid: int, pid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    if not db.get(Person, pid):
        raise HTTPException(404, "person not found")
    out = service.person_detail(db, project, require_thinker(db, project, tid), pid)
    db.commit()
    return out


@router.get("/thinkers/{tid}/persons/{pid}/cited-back")
def cited_back(tid: int, pid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    return service.cited_back(db, project, require_thinker(db, project, tid), pid)


@router.get("/thinkers/{tid}/timeline")
def timeline(tid: int, f=Depends(query.filters), project: Project = Depends(current_project), db: Session = Depends(get_db)):
    return query.timeline(db, require_thinker(db, project, tid), f)


class RunIn(BaseModel):
    use_llm: bool = False
    cap_usd: float = 5.0
    dry_run: bool = False
    top: int = 40
    min_events: int = 1
    only_missing: bool = False


@router.post("/thinkers/{tid}/run")
def run(tid: int, body: RunIn, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    """Judge every person the thinker cites. Rules always; with use_llm the top persons go to the AI, within cap_usd."""
    t = require_thinker(db, project, tid)
    return service.run_thinker(db, project, t, use_llm=body.use_llm, cap_usd=max(0.0, body.cap_usd), dry_run=body.dry_run,
                               top=max(0, body.top), min_events=max(1, body.min_events), only_missing=body.only_missing)


# ---------------------------------------------------------------- judgments and overrides

class OverrideIn(BaseModel):
    person_id: int
    cited_work_id: Optional[int] = None
    depth: Optional[str] = None
    relations: Optional[list[dict]] = None
    rationale: Optional[str] = None
    summary: Optional[str] = None


@router.put("/thinkers/{tid}/judgment")
def put_judgment(tid: int, body: OverrideIn, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    """A human decision about one person (or one of their works). Re-runs never overwrite it."""
    t = require_thinker(db, project, tid)
    if not db.get(Person, body.person_id):
        raise HTTPException(404, "person not found")
    if body.cited_work_id:
        cw = db.get(CitedWork, body.cited_work_id)
        if not cw or cw.person_id != body.person_id:
            raise HTTPException(404, "cited work not found for this person")
    schema = service.ensure_schemas(db, project.id)
    try:
        j = service.override(db, project, schema, t.id, body.person_id, body.cited_work_id, body.depth, body.relations,
                             body.rationale, body.summary)
    except ValueError as e:
        raise HTTPException(400, str(e))
    db.commit()
    return service.j_out(j, schema.depth_list() + [rules.NA_DEPTH], {r["key"]: r["label"] for r in schema.relation_list()})


def _judgment_or_404(db: Session, project: Project, jid: int) -> EngagementJudgment:
    j = db.get(EngagementJudgment, jid)
    if not j or j.project_id != project.id:
        raise HTTPException(404, "judgment not found")
    return j


@router.get("/judgments/{jid}/history")
def history(jid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    j = _judgment_or_404(db, project, jid)
    rows = db.scalars(select(EngagementHistory).where(EngagementHistory.judgment_id == j.id).order_by(EngagementHistory.id.desc()))
    return [{"id": h.id, "at": h.at.isoformat(), "actor": h.actor, "action": h.action,
             "before": json.loads(h.before or "{}"), "after": json.loads(h.after or "{}")} for h in rows]


@router.delete("/judgments/{jid}")
def revert(jid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    """Drop a judgment and, if it is a person or work with citations, re-judge it by rules."""
    j = _judgment_or_404(db, project, jid)
    schema = db.get(EngagementSchema, j.schema_id)
    t, pid, cid = db.get(service.Thinker, j.thinker_id), j.person_id, j.cited_work_id
    db.execute(delete(EngagementHistory).where(EngagementHistory.judgment_id == j.id))
    db.delete(j)
    db.flush()
    new = service.reclassify_one(db, project, schema, t, pid, cid)
    db.commit()
    return service.j_out(new, schema.depth_list() + [rules.NA_DEPTH], {r["key"]: r["label"] for r in schema.relation_list()}) if new else {"deleted": jid}


@router.get("/events/{eid}/explain")
def explain(eid: int, use_ai: bool = False, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    """A short paragraph on what one citation is doing. Rule-based unless ?use_ai=true and an AI provider is set."""
    return service.explain(db, project, eid, use_ai=use_ai)


@router.get("/status")
def status():
    return {"ai": ai.status(), "available": ai.available()}
