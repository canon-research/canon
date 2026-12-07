"""Collaboration & access (DESIGN.md §3.11, §3.1 sharing): users and roles, comments and suggestions, share links,
and optional sync. Everything is off until the owner switches on multi-user mode; a downloaded Canon stays a local,
single-user tool with no sign-in. See docs/features/collaboration.md.
"""
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..projects import set_access_checker
from . import auth, comments, members, sharing, sync
from .comments import register_target  # noqa: F401  (for other features' suggestion targets)
from .models import Comment, ShareLink

ORDER = 50
DEMO_TOKEN = "demo-thornfield-universe"

_router = APIRouter()
for _m in (members, comments, sharing, sync):
    _router.include_router(_m.router)
_router.include_router(sharing.public)
_router.include_router(sync.wire)

set_access_checker(auth.access_checker)


router = _router  # mounted automatically; the auth middleware is installed by canon.api


# ---------------------------------------------------------------- project hooks

PORTABLE = ("thinker", "person", "work")


def export_project(db: Session, project_id: int) -> dict:
    """Comments on things that have stable keys (thinkers, persons, texts). Ids of memos, hypotheses and the like
    differ between installs, so their comments stay behind rather than land on the wrong item."""
    from ...portable import Refs

    refs = Refs(db)
    rows = list(db.scalars(select(Comment).where(Comment.project_id == project_id, Comment.entity.in_(PORTABLE))
                           .order_by(Comment.id)))
    index = {c.id: i for i, c in enumerate(rows)}
    out = []
    for c in rows:
        ref = {"thinker": refs.thinker, "person": refs.person, "work": refs.work}[c.entity](int(c.entity_id)) \
            if c.entity_id.isdigit() else None
        if ref:
            out.append({"entity": c.entity, "ref": ref, "parent": index.get(c.parent_id), "author": c.author_name,
                        "body": c.body, "resolved": c.resolved, "suggestion": c.get_suggestion(),
                        "created_at": c.created_at.isoformat() if c.created_at else None})
    return {"comments": out}


def import_project(db: Session, project_id: int, data: dict, ctx) -> None:
    made: list[Comment | None] = []
    for d in data.get("comments") or []:
        eid = {"thinker": ctx.thinker, "person": ctx.person, "work": ctx.work}.get(d.get("entity"), lambda r: None)(d.get("ref"))
        if not eid:
            made.append(None)
            continue
        parent = made[d["parent"]] if isinstance(d.get("parent"), int) and d["parent"] < len(made) else None
        c = Comment(project_id=project_id, entity=d["entity"], entity_id=str(eid), parent_id=parent.id if parent else None,
                    author_name=d.get("author") or "", body=d.get("body") or "", resolved=bool(d.get("resolved")))
        try:
            if d.get("created_at"):
                c.created_at = datetime.fromisoformat(d["created_at"])
        except (TypeError, ValueError):
            pass
        db.add(c)
        db.flush()
        made.append(c)


def on_project_deleted(db: Session, pid: int) -> None:
    pass  # every table here cascades from the project


# ---------------------------------------------------------------- read-only demo

def seed_demo(db: Session, project_id: int) -> None:
    from ...api import Filters, universe
    from ...models import Thinker

    thinkers = list(db.scalars(select(Thinker).order_by(Thinker.id)))
    notes = [
        ("The rent-as-obligation framing in chapter 3 is the hinge of the whole account; worth a memo.", "Reviewer (example)"),
        ("Agreed. Check the 1911 text before leaning on it: the later edition softens the claim.", "Co-author (example)"),
    ]
    t = next((x for x in thinkers if x.name.startswith("Thornfield")), thinkers[0] if thinkers else None)
    others = [x for x in thinkers if t and x.id != t.id]
    if t:
        first = Comment(project_id=project_id, entity="thinker", entity_id=str(t.id), author_name=notes[0][1], body=notes[0][0])
        db.add(first)
        db.flush()
        db.add(Comment(project_id=project_id, entity="thinker", entity_id=str(t.id), parent_id=first.id,
                       author_name=notes[1][1], body=notes[1][0]))
    if others:
        db.add(Comment(project_id=project_id, entity="thinker", entity_id=str(others[0].id), author_name="Reviewer (example)",
                       body="Resolved: the credit-chain citations are now all verified.", resolved=True))
    if t:
        snap = universe(t.id, Filters(), db)
        link = sharing.make_link(db, project_id, "universe", f"Citation universe: {t.name}", snap, "public",
                                 route=f"#/thinker/{t.id}/universe", token=DEMO_TOKEN)
        link.created_by_name = "Canon demo"
    auth.log(db, project_id, None, "comment.added", "Example comments added", "thinker")
    db.flush()


def static_paths(db: Session, project_id: int) -> list[str]:
    from ...models import Thinker

    paths = ["/collab/status", "/collab/me", "/collab/members", "/collab/invites", "/collab/shares", "/collab/sync",
             "/collab/activity", "/share/gallery"]
    paths += [f"/collab/comments?entity=thinker&entity_id={t}" for t in db.scalars(select(Thinker.id).order_by(Thinker.id))]
    for mod, model in (("memos", "Memo"), ("hypotheses", "Hypothesis")):
        try:
            import importlib

            M = getattr(importlib.import_module(f"canon.features.{mod}"), model)
            ent = model.lower()
            paths += [f"/collab/comments?entity={ent}&entity_id={i}"
                      for i in db.scalars(select(M.id).where(M.project_id == project_id))]
        except (ImportError, AttributeError):
            pass
    paths += [f"/share/{s.token}" for s in db.scalars(select(ShareLink).where(ShareLink.project_id == project_id,
                                                                            ShareLink.revoked.is_(False)))]
    return paths
