"""HTTP API for schools: /api/schools/…"""
from __future__ import annotations

import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ...deps import get_db
from ...models import CitationEvent, Person, Thinker, Work
from ..projects import Project, current_project, thinker_ids
from ..queue import Proposal
from . import analysis, core, suggest
from .models import CIRCLES, School, SchoolEvent, SchoolList, SchoolMember

router = APIRouter(prefix="/api/schools", tags=["schools"])


def _school_out(db: Session, project: Project, s: School) -> dict:
    row = next(r for r in core.school_list(db, project.id) if r["id"] == s.id)
    names = {r["id"]: r["name"] for r in core.school_list(db, project.id)}
    return {**row, "source": s.source, "created_at": s.created_at.isoformat(),
            "parents": [{"id": i, "name": names[i]} for i in row["parent_ids"]],
            "children": [{"id": i, "name": names[i]} for i in row["child_ids"]]}


@router.get("")
def index(project: Project = Depends(current_project), db: Session = Depends(get_db)):
    rows = core.school_list(db, project.id)
    edges = sum(len(r["parent_ids"]) for r in rows)
    trees = sum(1 for r in rows if not r["parent_ids"] and r["child_ids"])
    standalone = sum(1 for r in rows if not r["parent_ids"] and not r["child_ids"])
    return {"schools": rows, "counts": {"schools": len(rows), "trees": trees, "standalone": standalone, "edges": edges}}


@router.get("/status")
def status(project: Project = Depends(current_project), db: Session = Depends(get_db)):
    """The Autopilot line: is standing authority on, and how many tree changes await or were auto-applied."""
    q = select(Proposal.status, func.count()).where(Proposal.project_id == project.id, Proposal.kind.like("schools.%")).group_by(Proposal.status)
    c = dict(db.execute(q).all())
    return {"autopilot": project.autopilot, "pending": c.get("pending", 0), "auto_applied": c.get("auto_applied", 0)}


class SchoolIn(BaseModel):
    name: str
    description: str = ""
    color: Optional[str] = None
    parent_id: Optional[int] = None


@router.post("")
def create(body: SchoolIn, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    s = core.create_school(db, project.id, body.name, body.description, body.color, source="created by hand")
    if body.parent_id:
        core.add_edge(db, project.id, body.parent_id, s.id)
    db.commit()
    return _school_out(db, project, s)


@router.get("/people")
def people(q: str = "", school_id: Optional[int] = None, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    """Search persons to add to a school; shows how often held texts cite them."""
    q = q.strip()
    if len(q) < 2:
        return []
    like = f"%{q.lower()}%"
    rows = db.scalars(select(Person).where(or_(func.lower(Person.name).like(like), func.lower(Person.surname).like(like))).order_by(Person.name).limit(25)).all()
    tids = thinker_ids(db, project.id)
    wids = list(db.scalars(select(Work.id).where(Work.thinker_id.in_(tids)))) if tids else []
    counts = {}
    if rows and wids:
        counts = dict(db.execute(select(CitationEvent.person_id, func.count()).where(
            CitationEvent.person_id.in_([r.id for r in rows]), CitationEvent.work_id.in_(wids), CitationEvent.status != "rejected")
            .group_by(CitationEvent.person_id)).all())
    member = set(db.scalars(select(SchoolMember.person_id).where(SchoolMember.school_id == school_id))) if school_id else set()
    return [{"person_id": r.id, "name": r.name, "events": counts.get(r.id, 0), "member": r.id in member} for r in rows]


@router.get("/compare")
def compare(ids: str, cone: bool = True, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    try:
        return analysis.compare_schools(db, project.id, [int(i) for i in ids.split(",") if i.strip()], cone)
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.get("/thinker/{tid}")
def thinker_compare(tid: int, cone: bool = True, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    return analysis.thinker_vs_schools(db, project.id, tid, cone)


class SuggestIn(BaseModel):
    action: str  # members | grow | derive | discover | extend
    school_id: Optional[int] = None
    phrase: str = ""
    person_id: Optional[int] = None
    person_ids: list[int] = []
    thinker_ids: list[int] = []  # held thinkers to start from (their persons)
    name: Optional[str] = None
    use_ai: bool = True


@router.post("/suggest")
def suggest_run(body: SuggestIn, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    a = body.action
    if body.thinker_ids:
        mine = set(thinker_ids(db, project.id))
        body.person_ids = body.person_ids + [t.person_id for t in db.scalars(select(Thinker).where(Thinker.id.in_([i for i in body.thinker_ids if i in mine])))]
    if a == "members" or (a == "grow" and body.school_id):
        if not body.school_id:
            raise HTTPException(400, "school_id is required")
        return suggest.suggest_members(db, project, body.school_id, seeds=body.person_ids or None, use_ai=body.use_ai)
    if a == "grow":
        return suggest.grow_new_school(db, project, body.person_ids, name=body.name, use_ai=body.use_ai)
    if a == "derive":
        ids = [body.person_id] if body.person_id else body.person_ids[:1]
        return suggest.grow_new_school(db, project, ids, name=body.name, use_ai=body.use_ai, derive=True)
    if a == "discover":
        return suggest.discover_school(db, project, body.phrase, use_ai=body.use_ai)
    if a == "extend":
        if not body.school_id:
            raise HTTPException(400, "school_id is required")
        return suggest.extend_tree(db, project, body.school_id, use_ai=body.use_ai)
    raise HTTPException(400, "action must be members, grow, derive, discover or extend")


@router.get("/{sid}")
def detail(sid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    return _school_out(db, project, core.get_school(db, project.id, sid))


class SchoolPatch(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    color: Optional[str] = None


@router.patch("/{sid}")
def patch(sid: int, body: SchoolPatch, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    s = core.get_school(db, project.id, sid)
    if body.name is not None:
        core.rename_school(db, project.id, s, body.name)
    if body.description is not None:
        s.description = body.description
    if body.color:
        s.color = body.color
    db.commit()
    return _school_out(db, project, s)


@router.delete("/{sid}")
def delete(sid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    core.delete_school(db, project.id, sid)
    db.commit()
    return {"deleted": sid}


# ---- tree

class EdgeIn(BaseModel):
    school_id: int


@router.post("/{sid}/parents")
def add_parent(sid: int, body: EdgeIn, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    core.add_edge(db, project.id, body.school_id, sid)
    db.commit()
    return _school_out(db, project, core.get_school(db, project.id, sid))


@router.post("/{sid}/children")
def add_child(sid: int, body: EdgeIn, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    core.add_edge(db, project.id, sid, body.school_id)
    db.commit()
    return _school_out(db, project, core.get_school(db, project.id, sid))


@router.delete("/{sid}/parents/{other}")
def remove_parent(sid: int, other: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    core.get_school(db, project.id, sid)
    if not core.remove_edge(db, project.id, other, sid):
        raise HTTPException(404, "no such link")
    db.commit()
    return _school_out(db, project, core.get_school(db, project.id, sid))


@router.delete("/{sid}/children/{other}")
def remove_child(sid: int, other: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    core.get_school(db, project.id, sid)
    if not core.remove_edge(db, project.id, sid, other):
        raise HTTPException(404, "no such link")
    db.commit()
    return _school_out(db, project, core.get_school(db, project.id, sid))


# ---- members

class MemberIn(BaseModel):
    person_id: Optional[int] = None
    person_name: Optional[str] = None
    circle: str = "member"
    note: str = ""


class MemberPatch(BaseModel):
    circle: Optional[str] = None
    note: Optional[str] = None


def _roster(db: Session, project: Project, sid: int, cone: bool) -> list[dict]:
    direct = {m.person_id: m for m in db.scalars(select(SchoolMember).where(SchoolMember.school_id == sid))}
    ids = core.cone_ids(db, project.id, sid, cone)
    rows = {}
    for m in db.scalars(select(SchoolMember).where(SchoolMember.school_id.in_(ids))):
        if m.person_id not in rows or m.school_id == sid:
            rows[m.person_id] = m
    pids = list(rows)
    persons = {p.id: p for p in db.scalars(select(Person).where(Person.id.in_(pids)))} if pids else {}
    held = {t.person_id: t for t in db.scalars(select(Thinker).where(Thinker.person_id.in_(pids), Thinker.id.in_(thinker_ids(db, project.id) or [0])))} if pids else {}
    cites = {r["person_id"]: r for r in analysis.school_citations(db, project.id, sid, cone)["members"]}
    schools = {s.id: s.name for s in db.scalars(select(School).where(School.id.in_(ids)))}
    out = []
    for pid, m in rows.items():
        c = cites.get(pid, {})
        out.append({"person_id": pid, "name": persons[pid].name, "circle": m.circle, "added_by": m.added_by, "source": m.source,
                    "note": m.note, "added_at": m.added_at.isoformat(), "held": pid in held, "thinker_id": held[pid].id if pid in held else None,
                    "events": c.get("events", 0), "texts_citing": c.get("texts_citing", 0),
                    "direct": pid in direct, "from_school": schools.get(m.school_id)})
    out.sort(key=lambda r: ({"founder": 0, "member": 1, "associate": 2}[r["circle"]], -r["events"], r["name"]))
    return out


@router.get("/{sid}/members")
def members(sid: int, cone: bool = True, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    s = core.get_school(db, project.id, sid)
    return {"school": {"id": s.id, "name": s.name}, "cone": cone, "members": _roster(db, project, sid, cone),
            "note": "held = we hold at least one text by this person in this project (so the member is complete); otherwise they are known only from citations."}


@router.post("/{sid}/members")
def add_member(sid: int, body: MemberIn, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    p = core.resolve_person(db, body.person_id, body.person_name)
    if not core.add_member(db, project.id, sid, p.id, body.circle, source="added by hand", note=body.note):
        raise HTTPException(409, f"{p.name} is already in this school")
    db.commit()
    return {"person_id": p.id, "name": p.name}


@router.patch("/{sid}/members/{pid}")
def patch_member(sid: int, pid: int, body: MemberPatch, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    core.get_school(db, project.id, sid)
    m = db.scalar(select(SchoolMember).where(SchoolMember.school_id == sid, SchoolMember.person_id == pid))
    if not m:
        raise HTTPException(404, "not a member")
    if body.circle is not None:
        if body.circle not in CIRCLES:
            raise HTTPException(400, f"circle must be one of {', '.join(CIRCLES)}")
        m.circle = body.circle
    if body.note is not None:
        m.note = body.note
    db.commit()
    return {"person_id": pid, "circle": m.circle, "note": m.note}


@router.delete("/{sid}/members/{pid}")
def remove_member(sid: int, pid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    if not core.remove_member(db, project.id, sid, pid):
        raise HTTPException(404, "not a member")
    db.commit()
    return {"removed": pid}


@router.get("/{sid}/suggest-members")
def suggest_preview(sid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    """Preview of the rule-based candidates (nothing is queued)."""
    core.get_school(db, project.id, sid)
    have = set(db.scalars(select(SchoolMember.person_id).where(SchoolMember.school_id == sid)))
    seeds = set(core.cone_person_ids(db, project.id, sid, True))
    return {"candidates": suggest.cocitation_candidates(db, project.id, seeds, exclude=have, limit=12)}


# ---- analysis

@router.get("/{sid}/citations")
def citations(sid: int, cone: bool = True, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    return analysis.school_citations(db, project.id, sid, cone)


@router.get("/{sid}/cross")
def cross(sid: int, other: Optional[int] = None, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    return analysis.cross_entity(db, project.id, sid, other)


@router.get("/{sid}/growth")
def growth(sid: int, cone: bool = True, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    return analysis.growth(db, project.id, sid, cone)


# ---- saved lists

class ListIn(BaseModel):
    name: str
    kind: str = "papers"
    items: list[int]


def _list_out(db: Session, l: SchoolList) -> dict:
    ids = json.loads(l.items or "[]")
    if l.kind == "papers":
        labels = [{"id": w.id, "label": f"{w.title} ({w.year})", "work_id": w.id} for w in db.scalars(select(Work).where(Work.id.in_(ids)))] if ids else []
    else:
        labels = [{"id": t.id, "label": t.name, "thinker_id": t.id} for t in db.scalars(select(Thinker).where(Thinker.id.in_(ids)))] if ids else []
    return {"id": l.id, "name": l.name, "kind": l.kind, "items": labels, "created_at": l.created_at.isoformat()}


@router.get("/{sid}/lists")
def lists(sid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    core.get_school(db, project.id, sid)
    return [_list_out(db, l) for l in db.scalars(select(SchoolList).where(SchoolList.school_id == sid).order_by(SchoolList.id.desc()))]


@router.post("/{sid}/lists")
def save_list(sid: int, body: ListIn, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    core.get_school(db, project.id, sid)
    if body.kind not in ("papers", "authors"):
        raise HTTPException(400, "kind must be papers or authors")
    l = SchoolList(project_id=project.id, school_id=sid, name=body.name.strip() or "Saved list", kind=body.kind, items=json.dumps(body.items))
    db.add(l)
    db.commit()
    return _list_out(db, l)


@router.delete("/{sid}/lists/{lid}")
def delete_list(sid: int, lid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    core.get_school(db, project.id, sid)
    l = db.get(SchoolList, lid)
    if not l or l.school_id != sid:
        raise HTTPException(404, "list not found")
    db.delete(l)
    db.commit()
    return {"deleted": lid}
