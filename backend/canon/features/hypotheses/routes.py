"""Hypothesis API: objects, revision history, evidence links, claim tests, export."""
from __future__ import annotations

import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ...deps import get_db
from ...models import CitationEvent, CitedWork, Person, TextChunk, Work
from ..projects import Project, current_project, thinker_ids
from ..queue import propose, register
from .models import STANCES, STATUSES, TARGETS, ClaimTest, EvidenceLink, Hypothesis, HypothesisRevision, now
from .retrieval import best_excerpt
from .testing import run_test

router = APIRouter(prefix="/api", tags=["hypotheses"])


# ---------------------------------------------------------------- shaping

def get_hyp(db: Session, project: Project, hid: int) -> Hypothesis:
    h = db.get(Hypothesis, hid)
    if not h or h.project_id != project.id:
        raise HTTPException(404, "hypothesis not found")
    return h


def evidence_counts(db: Session, ids: list[int]) -> dict[int, dict]:
    out = {i: {s: 0 for s in STANCES} | {"total": 0} for i in ids}
    if ids:
        for hid, stance, n in db.execute(select(EvidenceLink.hypothesis_id, EvidenceLink.stance, func.count())
                                         .where(EvidenceLink.hypothesis_id.in_(ids))
                                         .group_by(EvidenceLink.hypothesis_id, EvidenceLink.stance)):
            out[hid][stance] = n
            out[hid]["total"] += n
    return out


def hyp_out(h: Hypothesis, counts: dict) -> dict:
    return {"id": h.id, "title": h.title, "statement": h.statement, "status": h.status, "confidence": h.confidence,
            "tags": h.tag_list(), "evidence": counts, "created_at": h.created_at.isoformat(),
            "updated_at": h.updated_at.isoformat()}


def evidence_out(db: Session, e: EvidenceLink) -> dict:
    d = {"id": e.id, "target_type": e.target_type, "target_id": e.target_id, "work_id": e.work_id, "page": e.page,
         "quote": e.quote, "stance": e.stance, "note": e.note, "added_by": e.added_by,
         "created_at": e.created_at.isoformat(), "label": "", "excerpt": e.quote, "printed_page": None,
         "work_title": None, "year": None, "open": None, "cited_work_id": None}
    ev = None
    if e.target_type == "event" and e.target_id:
        ev = db.get(CitationEvent, e.target_id)
        if ev:
            e.work_id, e.page = ev.work_id, ev.page
            p = db.get(Person, ev.person_id) if ev.person_id else None
            d["cited_work_id"] = ev.cited_work_id
            d["excerpt"] = ev.snippet or ev.raw
            d["label"] = f"Cites {p.name if p else 'unknown'}"
        else:
            d["label"] = "Citation event (removed)"
    if e.target_type == "memo" and e.target_id:
        from ..memos.models import Memo

        m = db.get(Memo, e.target_id)
        d["label"] = f"Memo: {m.title}" if m else "Memo (removed)"
        d["excerpt"] = (m.body[:240] if m else "") or e.quote
    wid = e.work_id or (ev.work_id if ev else None)
    if wid:
        w = db.get(Work, wid)
        if w:
            d["work_id"], d["work_title"], d["year"] = w.id, w.title, w.year
            pg = e.page or (ev.page if ev else None)
            d["page"] = pg
            ch = db.scalar(select(TextChunk).where(TextChunk.work_id == w.id, TextChunk.page == pg)) if pg else None
            d["printed_page"] = ch.printed_page if ch else None
            if e.target_type == "page" and not e.quote and ch:
                d["excerpt"] = best_excerpt(ch.text, [], 300)
            if not d["label"]:
                d["label"] = "Passage" if e.target_type == "passage" else "Page"
            d["open"] = {"workId": w.id, "page": pg or 1}
    return d


def detail(db: Session, h: Hypothesis) -> dict:
    revs = db.scalars(select(HypothesisRevision).where(HypothesisRevision.hypothesis_id == h.id)
                      .order_by(HypothesisRevision.n.desc())).all()
    ev = db.scalars(select(EvidenceLink).where(EvidenceLink.hypothesis_id == h.id).order_by(EvidenceLink.id)).all()
    return {**hyp_out(h, evidence_counts(db, [h.id])[h.id]),
            "revisions": [{"n": r.n, "statement": r.statement, "status": r.status, "confidence": r.confidence,
                           "note": r.note, "created_at": r.created_at.isoformat()} for r in revs],
            "links": [evidence_out(db, e) for e in ev],
            "tests": [test_brief(t) for t in db.scalars(select(ClaimTest).where(ClaimTest.hypothesis_id == h.id)
                                                        .order_by(ClaimTest.id.desc()))]}


def add_revision(db: Session, h: Hypothesis, note: str = "") -> None:
    n = (db.scalar(select(func.max(HypothesisRevision.n)).where(HypothesisRevision.hypothesis_id == h.id)) or 0) + 1
    db.add(HypothesisRevision(hypothesis_id=h.id, n=n, statement=h.statement, status=h.status,
                              confidence=h.confidence, note=note.strip()))


def _check(status=None, confidence=None, stance=None):
    if status is not None and status not in STATUSES:
        raise HTTPException(400, f"status must be one of {', '.join(STATUSES)}")
    if confidence is not None and not 0 <= confidence <= 1:
        raise HTTPException(400, "confidence must be between 0 and 1")
    if stance is not None and stance not in STANCES:
        raise HTTPException(400, f"stance must be one of {', '.join(STANCES)}")


def clean_tags(tags) -> str:
    seen = []
    for t in tags or []:
        t = str(t).strip()[:40]
        if t and t not in seen:
            seen.append(t)
    return json.dumps(seen)


# ---------------------------------------------------------------- hypotheses

class HypIn(BaseModel):
    title: str
    statement: str = ""
    status: str = "open"
    confidence: float = 0.5
    tags: list[str] = []
    note: str = ""


class HypPatch(BaseModel):
    title: Optional[str] = None
    statement: Optional[str] = None
    status: Optional[str] = None
    confidence: Optional[float] = None
    tags: Optional[list[str]] = None
    note: str = ""  # revision note, kept with the new revision


@router.get("/hypotheses")
def list_hypotheses(project: Project = Depends(current_project), db: Session = Depends(get_db)):
    hs = db.scalars(select(Hypothesis).where(Hypothesis.project_id == project.id)
                    .order_by(Hypothesis.updated_at.desc(), Hypothesis.id.desc())).all()
    counts = evidence_counts(db, [h.id for h in hs])
    return [hyp_out(h, counts[h.id]) for h in hs]


@router.post("/hypotheses")
def create_hypothesis(body: HypIn, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    if not body.title.strip():
        raise HTTPException(400, "a hypothesis needs a title")
    _check(body.status, body.confidence)
    h = Hypothesis(project_id=project.id, title=body.title.strip()[:300], statement=body.statement.strip(),
                   status=body.status, confidence=body.confidence, tags=clean_tags(body.tags))
    db.add(h)
    db.flush()
    add_revision(db, h, body.note or "First statement")
    db.commit()
    return detail(db, h)


@router.get("/hypotheses/{hid}")
def get_hypothesis(hid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    return detail(db, get_hyp(db, project, hid))


@router.patch("/hypotheses/{hid}")
def patch_hypothesis(hid: int, body: HypPatch, project: Project = Depends(current_project),
                     db: Session = Depends(get_db)):
    h = get_hyp(db, project, hid)
    _check(body.status, body.confidence)
    before = (h.statement, h.status, h.confidence)
    if body.title is not None:
        if not body.title.strip():
            raise HTTPException(400, "a hypothesis needs a title")
        h.title = body.title.strip()[:300]
    if body.statement is not None:
        h.statement = body.statement.strip()
    if body.status is not None:
        h.status = body.status
    if body.confidence is not None:
        h.confidence = body.confidence
    if body.tags is not None:
        h.tags = clean_tags(body.tags)
    if (h.statement, h.status, h.confidence) != before:
        add_revision(db, h, body.note)
    h.updated_at = now()
    db.commit()
    return detail(db, h)


@router.delete("/hypotheses/{hid}")
def delete_hypothesis(hid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    h = get_hyp(db, project, hid)
    db.delete(h)
    db.commit()
    return {"deleted": hid}


# ---------------------------------------------------------------- evidence

class EvidenceIn(BaseModel):
    target_type: str
    target_id: Optional[int] = None
    work_id: Optional[int] = None
    page: Optional[int] = None
    quote: str = ""
    stance: str = "support"
    note: str = ""
    added_by: str = "human"


class EvidencePatch(BaseModel):
    stance: Optional[str] = None
    note: Optional[str] = None


def add_evidence(db: Session, project: Project, h: Hypothesis, b: EvidenceIn) -> EvidenceLink:
    _check(stance=b.stance)
    if b.target_type not in TARGETS:
        raise HTTPException(400, f"target_type must be one of {', '.join(TARGETS)}")
    if b.added_by not in ("human", "ai"):
        raise HTTPException(400, "added_by must be human or ai")
    tids = thinker_ids(db, project.id)
    if b.target_type == "event":
        ev = db.get(CitationEvent, b.target_id or 0)
        w = db.get(Work, ev.work_id) if ev else None
        if not w or w.thinker_id not in tids:
            raise HTTPException(404, "citation event not found in this project")
    elif b.target_type == "memo":
        from ..memos.models import Memo

        m = db.get(Memo, b.target_id or 0)
        if not m or m.project_id != project.id:
            raise HTTPException(404, "memo not found")
    else:
        w = db.get(Work, b.work_id or 0)
        if not w or w.thinker_id not in tids:
            raise HTTPException(404, "work not found in this project")
        if not b.page or not db.scalar(select(TextChunk.id).where(TextChunk.work_id == w.id, TextChunk.page == b.page)):
            raise HTTPException(404, "page not found")
        if b.target_type == "passage" and not b.quote.strip():
            raise HTTPException(400, "a passage needs its quoted text")
    e = EvidenceLink(hypothesis_id=h.id, target_type=b.target_type, target_id=b.target_id if b.target_type in ("event", "memo") else None,
                     work_id=b.work_id if b.target_type in ("page", "passage") else None,
                     page=b.page if b.target_type in ("page", "passage") else None, quote=b.quote.strip(),
                     stance=b.stance, note=b.note, added_by=b.added_by)
    db.add(e)
    h.updated_at = now()
    db.flush()
    return e


@router.post("/hypotheses/{hid}/evidence")
def post_evidence(hid: int, body: EvidenceIn, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    h = get_hyp(db, project, hid)
    e = add_evidence(db, project, h, body)
    db.commit()
    return evidence_out(db, e)


def _link(db: Session, project: Project, lid: int) -> EvidenceLink:
    e = db.get(EvidenceLink, lid)
    h = db.get(Hypothesis, e.hypothesis_id) if e else None
    if not e or not h or h.project_id != project.id:
        raise HTTPException(404, "evidence link not found")
    return e


@router.patch("/evidence/{lid}")
def patch_evidence(lid: int, body: EvidencePatch, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    e = _link(db, project, lid)
    _check(stance=body.stance)
    if body.stance is not None:
        e.stance = body.stance
    if body.note is not None:
        e.note = body.note
    db.commit()
    return evidence_out(db, e)


@router.delete("/evidence/{lid}")
def delete_evidence(lid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    db.delete(_link(db, project, lid))
    db.commit()
    return {"deleted": lid}


# ---------------------------------------------------------------- claim tests

class TestIn(BaseModel):
    claim: Optional[str] = None  # a free claim; for a hypothesis the statement (or title) is used when omitted
    thinker_ids: list[int] = []  # default: every thinker in the project
    limit: int = 10
    use_ai: bool = True


def test_brief(t: ClaimTest) -> dict:
    return {"id": t.id, "hypothesis_id": t.hypothesis_id, "claim": t.claim, "counts": json.loads(t.counts or "{}"),
            "created_at": t.created_at.isoformat(), "passages": len(json.loads(t.results or "[]"))}


def test_out(t: ClaimTest) -> dict:
    return {**test_brief(t), "thinker_ids": json.loads(t.thinker_ids or "[]"), "results": json.loads(t.results or "[]"),
            "summary": t.summary, "ai": json.loads(t.ai or "{}")}


def execute_test(db: Session, project: Project, claim: str, hid: Optional[int], body: TestIn) -> ClaimTest:
    if not claim.strip():
        raise HTTPException(400, "there is no claim to test")
    allowed = thinker_ids(db, project.id)
    tids = [t for t in body.thinker_ids if t in allowed] if body.thinker_ids else allowed
    r = run_test(db, claim.strip(), tids, limit=max(3, min(body.limit, 25)), use_llm=body.use_ai)
    t = ClaimTest(project_id=project.id, hypothesis_id=hid, claim=claim.strip(), thinker_ids=json.dumps(tids),
                  results=json.dumps(r["results"]), counts=json.dumps(r["counts"]), summary=r["summary"],
                  ai=json.dumps(r["ai"]))
    db.add(t)
    db.commit()
    return t


@router.post("/hypotheses/{hid}/test")
def test_hypothesis(hid: int, body: TestIn, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    h = get_hyp(db, project, hid)
    return test_out(execute_test(db, project, body.claim or h.statement or h.title, h.id, body))


@router.post("/claims/test")
def test_free_claim(body: TestIn, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    return test_out(execute_test(db, project, body.claim or "", None, body))


@router.get("/claim-tests")
def list_tests(hypothesis_id: Optional[int] = None, project: Project = Depends(current_project),
               db: Session = Depends(get_db)):
    q = select(ClaimTest).where(ClaimTest.project_id == project.id).order_by(ClaimTest.id.desc()).limit(200)
    if hypothesis_id:
        q = q.where(ClaimTest.hypothesis_id == hypothesis_id)
    return [test_brief(t) for t in db.scalars(q)]


def _test(db: Session, project: Project, tid: int) -> ClaimTest:
    t = db.get(ClaimTest, tid)
    if not t or t.project_id != project.id:
        raise HTTPException(404, "claim test not found")
    return t


@router.get("/claim-tests/{tid}")
def get_test(tid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    return test_out(_test(db, project, tid))


@router.delete("/claim-tests/{tid}")
def delete_test(tid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    db.delete(_test(db, project, tid))
    db.commit()
    return {"deleted": tid}


class ProposeIn(BaseModel):
    hypothesis_id: int
    indices: list[int] = []  # passages of the test to propose; default: every passage that is not irrelevant


@router.post("/claim-tests/{tid}/propose")
def propose_evidence(tid: int, body: ProposeIn, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    """Queue passages from a test as evidence for review (or apply them at once under Autopilot)."""
    t = _test(db, project, tid)
    h = get_hyp(db, project, body.hypothesis_id)
    res = json.loads(t.results or "[]")
    idx = body.indices or [i for i, r in enumerate(res) if r["stance"] != "irrelevant"]
    meta = json.loads(t.ai or "{}").get("classify", {})
    src = f"{meta.get('provider')}:{meta.get('model')}" if meta.get("method") == "llm" else "heuristic"
    made = []
    for i in idx:
        if not 0 <= i < len(res):
            continue
        r = res[i]
        pl = {"hypothesis_id": h.id, "target_type": "passage", "work_id": r["work_id"], "page": r["page"],
              "quote": r["excerpt"], "stance": r["stance"], "note": r["reason"]}
        who = f"{r['thinker']}, {r['title']}, p. {r['printed_page'] or r['page']}"
        p = propose(db, project, "hypotheses.add_evidence", f"Add as {r['stance']} evidence for “{h.title}”: {who}",
                    pl, detail=r["reason"], source=src, group=f"Evidence for: {h.title}"[:120])
        made.append(p.id)
    db.commit()
    return {"proposals": made}


def _apply_add(db: Session, project_id: int, payload: dict) -> dict:
    project = db.get(Project, project_id)
    h = db.get(Hypothesis, payload["hypothesis_id"])
    if not h or h.project_id != project_id:
        raise ValueError("the hypothesis no longer exists")
    e = add_evidence(db, project, h, EvidenceIn(**{k: v for k, v in payload.items() if k != "hypothesis_id"}, added_by="ai"))
    return {"evidence_id": e.id}


def _undo_add(db: Session, project_id: int, payload: dict, info: dict) -> None:
    db.execute(delete(EvidenceLink).where(EvidenceLink.id == info.get("evidence_id")))


register("hypotheses.add_evidence", _apply_add, _undo_add, label="Add evidence to a hypothesis")


# ---------------------------------------------------------------- export

@router.get("/hypotheses/{hid}/export")
def export_hypothesis(hid: int, format: str = "markdown", style: str = "chicago",
                      project: Project = Depends(current_project), db: Session = Depends(get_db)):
    from ..memos.exporting import export_hypothesis as run

    return run(db, project, get_hyp(db, project, hid), format, style)
