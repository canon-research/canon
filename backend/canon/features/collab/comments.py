"""Comments and suggestion mode on memos, hypotheses and anything else with an id.

A comment hangs off (entity, entity_id) inside a project and may reply to another comment (`parent_id`). A comment can
carry a suggestion {field, original, proposed}: accepting it writes `proposed` into that field of the target row;
rejecting just marks it. Only memos (body) and hypotheses (statement) take suggestions; other features can add their
own with `register_target`.
"""
from __future__ import annotations

import importlib
import json
import re
from typing import Any, Callable, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...deps import get_db
from ..projects import Project, current_project
from . import auth
from .models import Comment, now, iso

router = APIRouter(prefix="/api/collab", tags=["collab"])
ENTITY = re.compile(r"^[a-z][a-z_]{1,29}$")


def _lazy(module: str, name: str) -> Callable[[], Any]:
    def get():
        try:
            return getattr(importlib.import_module(module), name)
        except (ImportError, AttributeError):
            return None
    return get


# entity -> (function returning the model class or None, fields a suggestion may change)
TARGETS: dict[str, tuple[Callable[[], Any], tuple[str, ...]]] = {
    "memo": (_lazy("canon.features.memos", "Memo"), ("body",)),
    "hypothesis": (_lazy("canon.features.hypotheses", "Hypothesis"), ("statement",)),
}


def register_target(entity: str, getter: Callable[[], Any], fields: tuple[str, ...]):
    """Let suggestions edit `fields` of the rows of another feature's model (`getter` returns the class or None)."""
    TARGETS[entity] = (getter, fields)


def comment_out(c: Comment) -> dict:
    return {"id": c.id, "entity": c.entity, "entity_id": c.entity_id, "parent_id": c.parent_id,
            "author_id": c.author_id, "author": c.author_name or "Local user", "body": c.body,
            "resolved": c.resolved, "suggestion": c.get_suggestion(), "suggestion_status": c.suggestion_status or None,
            "created_at": iso(c.created_at), "edited_at": iso(c.edited_at)}


def _get(db: Session, project: Project, cid: int) -> Comment:
    c = db.get(Comment, cid)
    if not c or c.project_id != project.id:
        raise HTTPException(404, "comment not found")
    return c


@router.get("/comments")
def list_comments(entity: Optional[str] = None, entity_id: Optional[str] = None, open_only: bool = False,
                  project: Project = Depends(current_project), db: Session = Depends(get_db)):
    q = select(Comment).where(Comment.project_id == project.id)
    if entity:
        q = q.where(Comment.entity == entity)
    if entity_id is not None:
        q = q.where(Comment.entity_id == str(entity_id))
    if open_only:
        q = q.where(Comment.resolved.is_(False))
    return [comment_out(c) for c in db.scalars(q.order_by(Comment.id))]


class SuggestionIn(BaseModel):
    field: str
    original: str = ""
    proposed: str


class CommentIn(BaseModel):
    entity: str
    entity_id: str | int
    body: str = ""
    parent_id: Optional[int] = None
    suggestion: Optional[SuggestionIn] = None


@router.post("/comments")
def add_comment(body: CommentIn, request: Request, project: Project = Depends(current_project),
                db: Session = Depends(get_db)):
    user = auth.user_from_request(request, db) if auth.enabled() else None
    if not ENTITY.match(body.entity):
        raise HTTPException(400, "entity must be a short lowercase name such as memo or hypothesis")
    text = body.body.strip()
    if not text and not body.suggestion:
        raise HTTPException(400, "write a comment first")
    parent = None
    if body.parent_id is not None:
        parent = _get(db, project, body.parent_id)
        if (parent.entity, parent.entity_id) != (body.entity, str(body.entity_id)):
            raise HTTPException(400, "a reply must be about the same thing as the comment it answers")
        if parent.parent_id:
            parent = db.get(Comment, parent.parent_id)  # threads are one level deep
    sug = ""
    if body.suggestion:
        target = TARGETS.get(body.entity)
        if not target:
            raise HTTPException(400, f"suggestions are only available on {', '.join(sorted(TARGETS))}")
        if body.suggestion.field not in target[1]:
            raise HTTPException(400, f"you can suggest changes to: {', '.join(target[1])}")
        if body.suggestion.proposed == body.suggestion.original:
            raise HTTPException(400, "the suggestion is the same as the original")
        sug = json.dumps(body.suggestion.model_dump())
    c = Comment(project_id=project.id, entity=body.entity, entity_id=str(body.entity_id),
                parent_id=parent.id if parent else None, author_id=user.id if user else None,
                author_name=user.name if user else "Local user", body=text, suggestion=sug,
                suggestion_status="pending" if sug else "")
    db.add(c)
    kind = "suggested a change to" if sug else "replied on" if parent else "commented on"
    auth.log(db, project.id, user, "comment.added", f"{c.author_name} {kind} {c.entity} {c.entity_id}",
             c.entity, c.entity_id)
    db.commit()
    return comment_out(c)


class CommentPatch(BaseModel):
    body: Optional[str] = None
    resolved: Optional[bool] = None


@router.patch("/comments/{cid}")
def patch_comment(cid: int, body: CommentPatch, request: Request, project: Project = Depends(current_project),
                  db: Session = Depends(get_db)):
    user = auth.user_from_request(request, db) if auth.enabled() else None
    c = _get(db, project, cid)
    if body.body is not None:
        if auth.enabled() and c.author_id != (user.id if user else None):
            raise HTTPException(403, "you can only edit your own comments")
        if not body.body.strip():
            raise HTTPException(400, "a comment can't be empty")
        c.body, c.edited_at = body.body.strip(), now()
    if body.resolved is not None:
        c.resolved = body.resolved
        auth.log(db, project.id, user, "comment.resolved" if body.resolved else "comment.reopened",
                 f"Thread on {c.entity} {c.entity_id} {'resolved' if body.resolved else 'reopened'}", c.entity, c.entity_id)
    db.commit()
    return comment_out(c)


@router.delete("/comments/{cid}")
def delete_comment(cid: int, request: Request, project: Project = Depends(current_project),
                   db: Session = Depends(get_db)):
    user = auth.user_from_request(request, db) if auth.enabled() else None
    c = _get(db, project, cid)
    if auth.enabled() and c.author_id != (user.id if user else None) and auth.role_of(db, user, project.id) != "owner":
        raise HTTPException(403, "you can only delete your own comments")
    db.delete(c)
    db.commit()
    return {"deleted": cid}


def _pending_suggestion(db: Session, project: Project, cid: int) -> tuple[Comment, dict]:
    c = _get(db, project, cid)
    sug = c.get_suggestion()
    if not sug:
        raise HTTPException(400, "this comment has no suggestion")
    if c.suggestion_status != "pending":
        raise HTTPException(409, f"this suggestion was already {c.suggestion_status}")
    return c, sug


class AcceptIn(BaseModel):
    force: bool = False  # apply even though the text changed since the suggestion was made


@router.post("/comments/{cid}/accept")
def accept(cid: int, request: Request, body: AcceptIn | None = None, project: Project = Depends(current_project),
           db: Session = Depends(get_db)):
    user = auth.user_from_request(request, db) if auth.enabled() else None
    c, sug = _pending_suggestion(db, project, cid)
    getter, fields = TARGETS.get(c.entity, (lambda: None, ()))
    model = getter()
    if model is None or sug["field"] not in fields:
        raise HTTPException(400, f"can't apply this suggestion: {c.entity} editing is not available in this install")
    try:
        row = db.get(model, int(c.entity_id))
    except ValueError:
        row = None
    if row is None or getattr(row, "project_id", project.id) != project.id:
        raise HTTPException(404, f"the {c.entity} this suggestion was made on no longer exists")
    current = getattr(row, sug["field"], None)
    if current != sug["original"] and not (body and body.force):
        raise HTTPException(409, f"the {sug['field']} has changed since this was suggested; review it and accept again to overwrite")
    setattr(row, sug["field"], sug["proposed"])
    c.suggestion_status, c.resolved = "accepted", True
    auth.log(db, project.id, user, "suggestion.accepted", f"Suggestion on {c.entity} {c.entity_id} accepted",
             c.entity, c.entity_id)
    db.commit()
    return comment_out(c)


@router.post("/comments/{cid}/reject")
def reject(cid: int, request: Request, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    user = auth.user_from_request(request, db) if auth.enabled() else None
    c, _ = _pending_suggestion(db, project, cid)
    c.suggestion_status, c.resolved = "rejected", True
    auth.log(db, project.id, user, "suggestion.rejected", f"Suggestion on {c.entity} {c.entity_id} rejected",
             c.entity, c.entity_id)
    db.commit()
    return comment_out(c)
