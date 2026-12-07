"""The approval queue ("Autopilot"): every change an AI step wants to make to your data is a Proposal.

With Autopilot off (the default) proposals wait for a click. With it on, they apply at once and stay listed, so any
of them can be undone. Features register what a kind of proposal does:

    from canon.features.queue import register, propose

    def apply(db, project_id, payload) -> dict:   # returns undo info (JSON-able)
    def undo(db, project_id, payload, undo_info) -> None
    register("schools.add_member", apply, undo, label="Add a thinker to a school")

    propose(db, project, "schools.add_member", "Add Polanyi to Substantivists", payload, source="ollama:llama3.1")
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import DateTime, ForeignKey, String, Text, func, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from ...db import Base
from ...deps import get_db
from ..projects import Project, current_project

ORDER = 5


def now():
    return datetime.now(timezone.utc)


class Proposal(Base):
    __tablename__ = "proposals"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(60), index=True)
    summary: Mapped[str] = mapped_column(Text)
    detail: Mapped[str] = mapped_column(Text, default="")  # why: the AI's rationale or the rule that fired
    payload: Mapped[str] = mapped_column(Text, default="{}")
    source: Mapped[str] = mapped_column(String(120), default="")  # "anthropic:claude-haiku-5-5", "heuristic", …
    group: Mapped[str] = mapped_column(String(120), default="")  # batch label, e.g. "Suggest members: Regulation School"
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    # pending | applied | auto_applied | rejected | undone | failed
    undo_info: Mapped[str] = mapped_column(Text, default="")
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    decided_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


@dataclass
class Kind:
    apply: Callable[[Session, int, dict], dict | None]
    undo: Callable[[Session, int, dict, dict], None] | None
    label: str


KINDS: dict[str, Kind] = {}


def register(kind: str, apply, undo=None, label: str = ""):
    KINDS[kind] = Kind(apply, undo, label or kind)


def _apply(db: Session, p: Proposal, status: str):
    k = KINDS.get(p.kind)
    if not k:
        raise HTTPException(400, f"unknown proposal kind {p.kind}")
    try:
        with db.begin_nested():
            info = k.apply(db, p.project_id, json.loads(p.payload or "{}")) or {}
    except HTTPException:
        raise
    except Exception as e:  # keep the proposal, show the failure
        p.status, p.error = "failed", str(e)[:1000]
        return
    p.status, p.undo_info, p.decided_at, p.error = status, json.dumps(info), now(), ""


def propose(db: Session, project: Project, kind: str, summary: str, payload: dict, *, detail: str = "",
            source: str = "", group: str = "", autopilot: bool | None = None) -> Proposal:
    """Queue (or, under Autopilot, apply) one change. Commits nothing; the caller commits."""
    if kind not in KINDS:
        raise ValueError(f"unregistered proposal kind {kind}")
    p = Proposal(project_id=project.id, kind=kind, summary=summary[:2000], detail=detail, payload=json.dumps(payload),
                 source=source[:120], group=group[:120])
    db.add(p)
    db.flush()
    if project.autopilot if autopilot is None else autopilot:
        _apply(db, p, "auto_applied")
    return p


def out(p: Proposal) -> dict:
    return {"id": p.id, "kind": p.kind, "label": KINDS[p.kind].label if p.kind in KINDS else p.kind,
            "summary": p.summary, "detail": p.detail, "payload": json.loads(p.payload or "{}"), "source": p.source,
            "group": p.group, "status": p.status, "error": p.error or None,
            "undoable": p.status in ("applied", "auto_applied") and bool(KINDS.get(p.kind) and KINDS[p.kind].undo),
            "created_at": p.created_at.isoformat() if p.created_at else None,
            "decided_at": p.decided_at.isoformat() if p.decided_at else None}


router = APIRouter(prefix="/api/queue", tags=["queue"])


@router.get("")
def list_queue(status: Optional[str] = None, kind: Optional[str] = None, limit: int = 300,
               project: Project = Depends(current_project), db: Session = Depends(get_db)):
    q = select(Proposal).where(Proposal.project_id == project.id)
    if status:
        q = q.where(Proposal.status.in_(status.split(",")))
    if kind:
        q = q.where(Proposal.kind.like(kind.rstrip("*") + "%"))
    counts = dict(db.execute(select(Proposal.status, func.count()).where(Proposal.project_id == project.id)
                             .group_by(Proposal.status)).all())
    return {"autopilot": project.autopilot, "counts": counts,
            "items": [out(p) for p in db.scalars(q.order_by(Proposal.id.desc()).limit(min(limit, 2000)))]}


def _mine(db: Session, project: Project, pid: int) -> Proposal:
    p = db.get(Proposal, pid)
    if not p or p.project_id != project.id:
        raise HTTPException(404, "proposal not found")
    return p


@router.post("/{pid}/approve")
def approve(pid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    p = _mine(db, project, pid)
    if p.status not in ("pending", "failed", "rejected"):
        raise HTTPException(400, f"proposal is {p.status}")
    _apply(db, p, "applied")
    db.commit()
    return out(p)


@router.post("/{pid}/reject")
def reject(pid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    p = _mine(db, project, pid)
    if p.status != "pending" and p.status != "failed":
        raise HTTPException(400, f"proposal is {p.status}")
    p.status, p.decided_at = "rejected", now()
    db.commit()
    return out(p)


@router.post("/{pid}/undo")
def undo(pid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    p = _mine(db, project, pid)
    k = KINDS.get(p.kind)
    if p.status not in ("applied", "auto_applied") or not k or not k.undo:
        raise HTTPException(400, "this change can't be undone")
    with db.begin_nested():
        k.undo(db, p.project_id, json.loads(p.payload or "{}"), json.loads(p.undo_info or "{}"))
    p.status, p.decided_at = "undone", now()
    db.commit()
    return out(p)


class BulkIn(BaseModel):
    ids: list[int] = []
    group: Optional[str] = None
    action: str  # approve | reject


@router.post("/bulk")
def bulk(body: BulkIn, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    q = select(Proposal).where(Proposal.project_id == project.id, Proposal.status == "pending")
    if body.ids:
        q = q.where(Proposal.id.in_(body.ids))
    if body.group:
        q = q.where(Proposal.group == body.group)
    n = 0
    for p in db.scalars(q).all():
        if body.action == "approve":
            _apply(db, p, "applied")
        elif body.action == "reject":
            p.status, p.decided_at = "rejected", now()
        else:
            raise HTTPException(400, "action must be approve or reject")
        n += 1
    db.commit()
    return {"done": n}


def export_project(db: Session, project_id: int) -> dict:
    return {"pending": [{"kind": p.kind, "summary": p.summary, "detail": p.detail, "payload": json.loads(p.payload),
                         "source": p.source, "group": p.group}
                        for p in db.scalars(select(Proposal).where(Proposal.project_id == project_id,
                                                                   Proposal.status == "pending"))]}


def import_project(db: Session, project_id: int, data: dict, ctx) -> None:
    # Payloads hold ids from the exporting install, so pending proposals are not carried over; note them instead.
    n = len(data.get("pending") or [])
    if n:
        ctx.warnings.append(f"{n} pending AI proposals were not imported; run the suggestions again here.")


def static_paths(db: Session, project_id: int) -> list[str]:
    return ["/queue"] + [f"/queue?status={s}" for s in ("pending", "applied", "auto_applied", "rejected", "undone", "failed")]
