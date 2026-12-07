"""Hypotheses (DESIGN.md §3.8): explicit claims with a revision history, evidence links with a stance, and a
"test this claim against the corpus" action that surfaces passages with an AI-judged (or rule-judged) fit."""
from __future__ import annotations

import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models import CitationEvent, TextChunk, Work
from ...portable import Refs
from .models import ClaimTest, EvidenceLink, Hypothesis, HypothesisRevision, new_uid
from .routes import add_revision, router  # noqa: F401

SEEDS = [
    {"title": "Ground rent drove enclosure and the land market",
     "statement": "Ground rent drove enclosure and the making of the land market.",
     "status": "open", "confidence": 0.5, "tags": ["land", "rent", "transition"],
     "rev": ("supported", 0.7, "Two passages tie rent to the making of the land market; one qualifies it. Raising confidence.")},
    {"title": "Fiscal capacity and credit built the modern state",
     "statement": "Fiscal capacity and credit built the modern state.",
     "status": "open", "confidence": 0.5, "tags": ["state formation", "credit"],
     "rev": ("open", 0.6, "Most passages support it, but several qualify it, so the claim stays open.")},
]


def seed_demo(db: Session, project_id: int) -> None:
    from ..projects import thinker_ids
    from .testing import run_test

    tids = thinker_ids(db, project_id)
    if db.scalar(select(Hypothesis.id).where(Hypothesis.project_id == project_id).limit(1)):
        return
    for s in SEEDS:
        h = Hypothesis(project_id=project_id, title=s["title"], statement=s["statement"], status="open",
                       confidence=s["confidence"], tags='["' + '", "'.join(s["tags"]) + '"]')
        db.add(h)
        db.flush()
        add_revision(db, h, "First statement")
        r = run_test(db, h.statement, tids, limit=8, use_llm=False)
        db.add(ClaimTest(project_id=project_id, hypothesis_id=h.id, claim=h.statement, thinker_ids=str(tids),
                         results=json.dumps(r["results"]), counts=json.dumps(r["counts"]),
                         summary=r["summary"], ai=json.dumps(r["ai"])))
        n = 0
        for p in r["results"]:
            if p["stance"] == "irrelevant" or n >= 5:
                continue
            db.add(EvidenceLink(hypothesis_id=h.id, target_type="passage", work_id=p["work_id"], page=p["page"],
                                quote=p["excerpt"], stance=p["stance"], note=p["reason"], added_by="ai"))
            n += 1
        status, conf, note = s["rev"]
        h.status, h.confidence = status, conf
        add_revision(db, h, note)
        db.flush()


def static_paths(db: Session, project_id: int) -> list[str]:
    paths = ["/hypotheses"]
    for h in db.scalars(select(Hypothesis).where(Hypothesis.project_id == project_id)):
        paths.append(f"/hypotheses/{h.id}")
        paths += [f"/hypotheses/{h.id}/export?format={f}&style=chicago" for f in ("markdown", "latex", "bibtex")]
        paths += [f"/claim-tests/{t}" for t in db.scalars(select(ClaimTest.id).where(ClaimTest.hypothesis_id == h.id))]
    return paths


def export_project(db: Session, project_id: int) -> dict:
    refs = Refs(db)
    out = []
    for h in db.scalars(select(Hypothesis).where(Hypothesis.project_id == project_id).order_by(Hypothesis.id)):
        links = []
        for e in db.scalars(select(EvidenceLink).where(EvidenceLink.hypothesis_id == h.id).order_by(EvidenceLink.id)):
            d = {"target_type": e.target_type, "stance": e.stance, "note": e.note, "quote": e.quote,
                 "added_by": e.added_by, "created_at": e.created_at.isoformat()}
            if e.target_type == "event":
                d["event"] = refs.event(e.target_id)
            elif e.target_type == "memo":
                continue  # exported with the memos, which know their own portable ids
            else:
                d["work"], d["page"] = refs.work(e.work_id), e.page
            links.append(d)
        revs = [{"n": r.n, "statement": r.statement, "status": r.status, "confidence": r.confidence, "note": r.note,
                 "created_at": r.created_at.isoformat()}
                for r in db.scalars(select(HypothesisRevision).where(HypothesisRevision.hypothesis_id == h.id)
                                    .order_by(HypothesisRevision.n))]
        tests = [{"claim": t.claim, "results": json.loads(t.results or "[]"),
                  "counts": json.loads(t.counts or "{}"), "summary": t.summary,
                  "ai": json.loads(t.ai or "{}"), "created_at": t.created_at.isoformat()}
                 for t in db.scalars(select(ClaimTest).where(ClaimTest.hypothesis_id == h.id).order_by(ClaimTest.id))]
        for t in tests:
            for r in t["results"]:
                r["work"] = refs.work(r.pop("work_id", None))
        out.append({"uid": h.uid, "title": h.title, "statement": h.statement, "status": h.status,
                    "confidence": h.confidence, "tags": h.tag_list(), "created_at": h.created_at.isoformat(),
                    "revisions": revs, "evidence": links, "tests": tests})
    return {"hypotheses": out}


def import_project(db: Session, project_id: int, data: dict, ctx) -> None:
    from datetime import datetime

    def when(s):
        try:
            return datetime.fromisoformat(s)
        except (TypeError, ValueError):
            return None

    for hd in data.get("hypotheses", []):
        h = Hypothesis(project_id=project_id, uid=hd.get("uid") or new_uid(), title=hd["title"],
                       statement=hd.get("statement", ""), status=hd.get("status", "open"),
                       confidence=hd.get("confidence", 0.5), tags=json.dumps(hd.get("tags", [])))
        if when(hd.get("created_at")):
            h.created_at = when(hd["created_at"])
        db.add(h)
        db.flush()
        for r in hd.get("revisions", []):
            db.add(HypothesisRevision(hypothesis_id=h.id, n=r["n"], statement=r.get("statement", ""),
                                      status=r.get("status", "open"), confidence=r.get("confidence", 0.5),
                                      note=r.get("note", ""), created_at=when(r.get("created_at")) or h.created_at))
        for e in hd.get("evidence", []):
            link = EvidenceLink(hypothesis_id=h.id, target_type=e["target_type"], stance=e["stance"],
                                note=e.get("note", ""), quote=e.get("quote", ""), added_by=e.get("added_by", "human"),
                                created_at=when(e.get("created_at")) or h.created_at)
            if e["target_type"] == "event":
                link.target_id = ctx.event(e.get("event"))
                if not link.target_id:
                    ctx.warnings.append(f"Hypothesis “{h.title}”: a citation event link could not be matched")
                    continue
            else:
                link.work_id, link.page = ctx.work(e.get("work")), e.get("page")
                if not link.work_id:
                    ctx.warnings.append(f"Hypothesis “{h.title}”: evidence from a text this install does not hold was dropped")
                    continue
            db.add(link)
        for t in hd.get("tests", []):
            for r in t.get("results", []):
                r["work_id"] = ctx.work(r.pop("work", None))
            db.add(ClaimTest(project_id=project_id, hypothesis_id=h.id, claim=t["claim"],
                             results=json.dumps([r for r in t.get("results", []) if r["work_id"]]),
                             counts=json.dumps(t.get("counts", {})), summary=t.get("summary", ""),
                             ai=json.dumps(t.get("ai", {})), created_at=when(t.get("created_at")) or h.created_at))
