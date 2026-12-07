"""Cohorts (DESIGN.md §3.8): a school, a tradition or a debate named by a phrase, tested against one thinker.

Pipeline, one endpoint per step (POST /api/cohorts/{id}/steps/{plan|members|check|dossiers|memo|all}):
plan -> name members -> check each against the thinker's ledger -> a dossier per engaged member -> a synthesis memo.
Every AI step has a rule-based fallback, logs its model and cost, and refuses to pass the cohort's spending cap.
"""
from __future__ import annotations

import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...deps import get_db
from ...models import Person
from ...portable import ImportCtx, Refs
from ..projects import Project, current_project, require_thinker
from . import pipeline as pl
from .models import CIRCLES, Cohort, CohortMember

ORDER = 100
router = APIRouter(prefix="/api/cohorts", tags=["cohorts"])


def _mine(db: Session, project: Project, cid: int) -> Cohort:
    c = db.get(Cohort, cid)
    if not c or c.project_id != project.id:
        raise HTTPException(404, "cohort not found")
    return c


def _member(db: Session, c: Cohort, mid: int) -> CohortMember:
    m = db.get(CohortMember, mid)
    if not m or m.cohort_id != c.id:
        raise HTTPException(404, "member not found")
    return m


def member_out(m: CohortMember) -> dict:
    return {"id": m.id, "person_id": m.person_id, "name": m.name, "circle": m.circle, "origin": m.origin, "why": m.why,
            "match_note": m.match_note, "engaged": m.engaged, "checked": m.checked, "events": m.events, "texts": m.texts,
            "year_first": m.year_first, "year_last": m.year_last, "works_held": m.works_held, "works_cited": m.works_cited,
            "lenses": pl.jload(m.lenses, []), "dossier": m.dossier, "dossier_model": m.dossier_model,
            "dossier_cost": m.dossier_cost, "pair_status": m.pair_status, "decision": m.decision}


def cohort_out(db: Session, c: Cohort, detail: bool = True) -> dict:
    t = pl.thinker_of(db, c)
    est = pl.estimates(db, c)
    c.estimate_usd = est["remaining"]
    ms = db.scalars(select(CohortMember).where(CohortMember.cohort_id == c.id).order_by(CohortMember.id)).all()
    kept = [m for m in ms if m.decision == "keep"]
    out = {"id": c.id, "phrase": c.phrase, "thinker_id": c.thinker_id, "thinker": t.name if t else None,
           "status": pl.derive_status(db, c), "cap_usd": c.cap_usd, "spent_usd": round(c.spent_usd, 5),
           "estimate_usd": c.estimate_usd, "status_line": pl.status_line(db, c, est), "thesis": c.thesis,
           "members": len(ms), "engaged": sum(m.engaged for m in kept), "never_cited": sum(m.checked and not m.engaged for m in kept),
           "created_at": c.created_at.isoformat() if c.created_at else None}
    if detail:
        out.update({"plan": c.plan, "plan_model": c.plan_model, "memo": c.memo, "estimates": est,
                    "steps": pl.jload(c.steps, {}), "member_list": [member_out(m) for m in ms],
                    "estimate_text": f"≈ ${est['remaining']:.2f} (cap ${c.cap_usd:.2f})"})
    return out


class CohortIn(BaseModel):
    phrase: str
    thinker_id: int
    cap_usd: float = 10.0


class CohortPatch(BaseModel):
    phrase: Optional[str] = None
    cap_usd: Optional[float] = None
    plan: Optional[str] = None
    thesis: Optional[str] = None
    memo: Optional[str] = None
    stopped: Optional[bool] = None


@router.get("")
def list_cohorts(project: Project = Depends(current_project), db: Session = Depends(get_db)):
    return [cohort_out(db, c, detail=False) for c in
            db.scalars(select(Cohort).where(Cohort.project_id == project.id).order_by(Cohort.id.desc()))]


@router.post("")
def create_cohort(body: CohortIn, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    phrase = body.phrase.strip()
    if not phrase:
        raise HTTPException(400, "give the cohort a phrase, e.g. \"the fiscal-military state\"")
    if body.cap_usd < 0:
        raise HTTPException(400, "the cap can't be negative")
    require_thinker(db, project, body.thinker_id)
    c = Cohort(project_id=project.id, phrase=phrase[:300], thinker_id=body.thinker_id, cap_usd=body.cap_usd)
    db.add(c)
    db.commit()
    return cohort_out(db, c)


@router.get("/{cid}")
def get_cohort(cid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    return cohort_out(db, _mine(db, project, cid))


@router.patch("/{cid}")
def patch_cohort(cid: int, body: CohortPatch, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    c = _mine(db, project, cid)
    for f in ("phrase", "plan", "thesis", "memo"):
        v = getattr(body, f)
        if v is not None:
            setattr(c, f, v.strip() if f == "phrase" else v)
    if body.cap_usd is not None:
        if body.cap_usd < 0:
            raise HTTPException(400, "the cap can't be negative")
        c.cap_usd = body.cap_usd
    if body.stopped is True:
        c.status = "stopped"
    elif body.stopped is False and c.status == "stopped":
        c.status = "draft"
        c.status = pl.derive_status(db, c)
    db.commit()
    return cohort_out(db, c)


@router.delete("/{cid}")
def delete_cohort(cid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    db.delete(_mine(db, project, cid))
    db.commit()
    return {"deleted": cid}


# ---- steps

STEPS = ("plan", "members", "check", "dossiers", "memo", "all")


@router.post("/{cid}/steps/{step}")
def run_step(cid: int, step: str, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    c = _mine(db, project, cid)
    if step not in STEPS:
        raise HTTPException(404, f"unknown step; use one of {', '.join(STEPS)}")
    if c.status == "stopped":
        raise HTTPException(400, "this cohort is stopped; resume it first")
    result: dict = {"step": step}
    try:
        if step == "plan":
            result["ai"] = pl.step_plan(db, c).as_dict()
        elif step == "members":
            res = pl.step_members(db, c, project)
            result.update(ai=res.as_dict(), added=res.extra.get("added", 0))
        elif step == "check":
            if not db.scalar(select(CohortMember.id).where(CohortMember.cohort_id == c.id).limit(1)):
                raise HTTPException(400, "name the members first (or add some by hand)")
            result.update(pl.step_check(db, c))
        elif step == "dossiers":
            if not any(m.checked for m in pl.kept(db, c)):
                raise HTTPException(400, "check the members against the ledger first")
            result.update(pl.step_dossiers(db, c))
        elif step == "memo":
            res = pl.step_memo(db, c)
            result["ai"] = res.as_dict()
        else:
            result.update(pl.run_all(db, c, project))
    except pl.CapExceeded as e:
        db.commit()
        raise HTTPException(400, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))
    c.status = pl.derive_status(db, c)
    db.commit()
    result["cohort"] = cohort_out(db, c)
    return result


# ---- members

class MemberIn(BaseModel):
    name: str = ""
    person_id: Optional[int] = None
    circle: str = "member"


class MemberPatch(BaseModel):
    decision: Optional[str] = None  # keep | strike
    circle: Optional[str] = None


@router.post("/{cid}/members")
def add_member(cid: int, body: MemberIn, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    c = _mine(db, project, cid)
    name = body.name.strip()
    if body.person_id and not db.get(Person, body.person_id):
        raise HTTPException(404, "person not found")
    if not name and not body.person_id:
        raise HTTPException(400, "give a name like 'Surname, Given'")
    m = pl.add_member(db, c, name or db.get(Person, body.person_id).name, body.circle, "human", person_id=body.person_id)
    if m is None:
        raise HTTPException(400, "already a member (or the target thinker themselves)")
    if m.person_id:
        pl.step_check_one(db, c, m)
    c.status = pl.derive_status(db, c)
    db.commit()
    return member_out(m)


@router.patch("/{cid}/members/{mid}")
def patch_member(cid: int, mid: int, body: MemberPatch, project: Project = Depends(current_project),
                 db: Session = Depends(get_db)):
    c = _mine(db, project, cid)
    m = _member(db, c, mid)
    if body.decision is not None:
        if body.decision not in ("keep", "strike"):
            raise HTTPException(400, "decision must be keep or strike")
        m.decision = body.decision
    if body.circle is not None:
        if body.circle not in CIRCLES:
            raise HTTPException(400, "circle must be founder, member or associate")
        m.circle = body.circle
    db.commit()
    return member_out(m)


@router.delete("/{cid}/members/{mid}")
def remove_member(cid: int, mid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    c = _mine(db, project, cid)
    db.delete(_member(db, c, mid))
    db.flush()
    c.status = pl.derive_status(db, c)
    db.commit()
    return {"deleted": mid}


@router.post("/{cid}/members/{mid}/again")
def member_again(cid: int, mid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    """Re-check one member against the ledger and write their dossier again."""
    c = _mine(db, project, cid)
    m = _member(db, c, mid)
    if c.status == "stopped":
        raise HTTPException(400, "this cohort is stopped; resume it first")
    if m.person_id is None:
        pl.step_check(db, c)
    try:
        if not m.engaged:
            pl.step_check_one(db, c, m)
        if not m.engaged:
            raise HTTPException(400, f"{m.name} is never cited by this thinker, so there is nothing to write about")
        res = pl.again(db, c, m)
    except pl.CapExceeded as e:
        raise HTTPException(400, str(e))
    c.status = pl.derive_status(db, c)
    db.commit()
    return {"member": member_out(m), "ai": res.as_dict(), "cohort": cohort_out(db, c)}


@router.get("/{cid}/people")
def people(cid: int, q: str = "", project: Project = Depends(current_project), db: Session = Depends(get_db)):
    """People the cohort's thinker cites, for adding members by hand."""
    c = _mine(db, project, cid)
    top = pl.corpus_summary(db, pl.thinker_of(db, c), 400)["top"]
    q = q.strip().lower()
    return [p for p in top if not q or q in p["name"].lower()][:20]


# ---------------------------------------------------------------- hooks

def export_project(db: Session, project_id: int) -> dict:
    refs = Refs(db)
    out = []
    for c in db.scalars(select(Cohort).where(Cohort.project_id == project_id).order_by(Cohort.id)):
        out.append({"phrase": c.phrase, "thinker": refs.thinker(c.thinker_id), "plan": c.plan, "plan_model": c.plan_model,
                    "thesis": c.thesis, "memo": c.memo, "status": c.status, "cap_usd": c.cap_usd, "spent_usd": c.spent_usd,
                    "steps": pl.jload(c.steps, {}),
                    "members": [{"person": refs.person(m.person_id), "name": m.name, "circle": m.circle, "origin": m.origin,
                                 "why": m.why, "match_note": m.match_note, "engaged": m.engaged, "checked": m.checked,
                                 "events": m.events, "texts": m.texts, "year_first": m.year_first, "year_last": m.year_last,
                                 "works_held": m.works_held, "works_cited": m.works_cited, "lenses": pl.jload(m.lenses, []),
                                 "dossier": m.dossier, "dossier_model": m.dossier_model, "dossier_cost": m.dossier_cost,
                                 "pair_status": m.pair_status, "decision": m.decision}
                                for m in db.scalars(select(CohortMember).where(CohortMember.cohort_id == c.id).order_by(CohortMember.id))]})
    return {"cohorts": out}


def import_project(db: Session, project_id: int, data: dict, ctx: ImportCtx) -> None:
    for d in data.get("cohorts") or []:
        tid = ctx.thinker(d.get("thinker"))
        if not tid:
            ctx.warnings.append(f"Cohort \"{d.get('phrase')}\" skipped: its thinker {d.get('thinker')} is not in this install.")
            continue
        c = Cohort(project_id=project_id, phrase=d["phrase"], thinker_id=tid, plan=d.get("plan", ""),
                   plan_model=d.get("plan_model", ""), thesis=d.get("thesis", ""), memo=d.get("memo", ""),
                   status=d.get("status", "draft"), cap_usd=d.get("cap_usd", 10.0), spent_usd=d.get("spent_usd", 0.0),
                   steps=json.dumps(d.get("steps") or {}))
        db.add(c)
        db.flush()
        for m in d.get("members") or []:
            db.add(CohortMember(cohort_id=c.id, person_id=ctx.person(m.get("person"), m.get("name")), name=m["name"],
                                circle=m.get("circle", "member"), origin=m.get("origin", "human"), why=m.get("why", ""),
                                match_note=m.get("match_note", ""), engaged=m.get("engaged", False),
                                checked=m.get("checked", False), events=m.get("events", 0), texts=m.get("texts", 0),
                                year_first=m.get("year_first"), year_last=m.get("year_last"),
                                works_held=m.get("works_held", 0), works_cited=m.get("works_cited", 0),
                                lenses=json.dumps(m.get("lenses") or []), dossier=m.get("dossier", ""),
                                dossier_model=m.get("dossier_model", ""), dossier_cost=m.get("dossier_cost", 0.0),
                                pair_status=m.get("pair_status", "pending"), decision=m.get("decision", "keep")))
    db.flush()


def seed_demo(db: Session, project_id: int) -> None:
    """One cohort run end to end with the rule-based steps (no AI, no network)."""
    from ...models import Thinker
    from ..projects import Project as P

    project = db.get(P, project_id)
    t = db.scalar(select(Thinker).where(Thinker.name.like("Reyes%")))
    if not project or not t or db.scalar(select(Cohort.id).where(Cohort.project_id == project_id).limit(1)):
        return
    c = Cohort(project_id=project_id, phrase="the fiscal-military state", thinker_id=t.id, cap_usd=10.0)
    db.add(c)
    db.flush()
    pl.step_plan(db, c)
    pl.step_members(db, c, project)
    for name, circle in (("Brewer, John", "founder"), ("Mann, Michael", "member")):  # named by hand; never cited in the sample
        pl.add_member(db, c, name, circle, "human", why="Named in the literature on the fiscal-military state")
    pl.step_check(db, c)
    pl.step_dossiers(db, c)
    pl.step_memo(db, c)
    c.status = pl.derive_status(db, c)
    db.flush()


def static_paths(db: Session, project_id: int) -> list[str]:
    ids = list(db.scalars(select(Cohort.id).where(Cohort.project_id == project_id)))
    return ["/cohorts"] + [f"/cohorts/{i}" for i in ids]
