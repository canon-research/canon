"""Share links: a frozen snapshot of something on screen, reachable by link or listed publicly.

The frontend posts the JSON it is displaying, so a link keeps working however the data changes afterwards and never
exposes more than what was shared. `GET /api/share/{token}` needs no sign-in (even in multi-user mode), except for
`private` links, which only project members can open.
"""
from __future__ import annotations

import json
import secrets
from datetime import timedelta
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ... import demo
from ...deps import get_db
from ..projects import Project, current_project
from . import auth, htmlexport
from .models import ShareLink, aware, iso, now

router = APIRouter(prefix="/api/collab", tags=["collab"])
public = APIRouter(prefix="/api/share", tags=["share"])
KINDS = ("universe", "compare", "triage", "school", "memo", "hypothesis", "view")
SCOPES = ("private", "link", "public")
MAX_SNAPSHOT = 8 * 1024 * 1024


def link_out(s: ShareLink, with_token: bool = True) -> dict:
    exp = aware(s.expires_at)
    state = "revoked" if s.revoked else "expired" if exp and exp < now() else "active"
    out = {"id": s.id, "kind": s.kind, "title": s.title, "route": s.route, "scope": s.scope, "state": state,
           "created_by": s.created_by_name or "Local user", "created_at": iso(s.created_at),
           "expires_at": iso(s.expires_at), "views": s.views}
    if with_token:
        out["token"] = s.token
        out["path"] = f"#/s/{s.token}"
    return out


def make_link(db: Session, project_id: int, kind: str, title: str, snapshot: Any, scope: str = "link",
              route: str = "", days: Optional[int] = None, user=None, token: str | None = None) -> ShareLink:
    if kind not in KINDS:
        raise HTTPException(400, f"kind must be one of {', '.join(KINDS)}")
    if scope not in SCOPES:
        raise HTTPException(400, f"scope must be one of {', '.join(SCOPES)}")
    blob = json.dumps(snapshot, ensure_ascii=False)
    if len(blob) > MAX_SNAPSHOT:
        raise HTTPException(413, "that snapshot is too large to share")
    s = ShareLink(project_id=project_id, kind=kind, title=title.strip()[:300] or "Untitled", route=route[:1000],
                  snapshot=blob, scope=scope, token=token or secrets.token_urlsafe(16),
                  created_by=user.id if user else None, created_by_name=user.name if user else "Local user",
                  expires_at=now() + timedelta(days=days) if days else None)
    db.add(s)
    auth.log(db, project_id, user, "share.created", f"Shared {kind} “{s.title}” ({scope})", "share")
    return s


class ShareIn(BaseModel):
    kind: str
    title: str
    snapshot: Any = None
    scope: str = "link"
    route: str = ""
    days: Optional[int] = None  # expire after this many days


@router.post("/shares")
def create_share(body: ShareIn, request: Request, project: Project = Depends(current_project),
                 db: Session = Depends(get_db)):
    user = auth.require(request, db, project, "owner")
    s = make_link(db, project.id, body.kind, body.title, body.snapshot, body.scope, body.route, body.days, user)
    db.commit()
    return link_out(s)


@router.get("/shares")
def list_shares(request: Request, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    role = auth.role_of(db, auth.user_from_request(request, db), project.id) if auth.enabled() else "owner"
    rows = db.scalars(select(ShareLink).where(ShareLink.project_id == project.id).order_by(ShareLink.id.desc()))
    return [link_out(s, with_token=role in ("owner", "editor")) for s in rows]


class SharePatch(BaseModel):
    title: Optional[str] = None
    scope: Optional[str] = None
    revoked: Optional[bool] = None
    days: Optional[int] = None


def _own(db: Session, project: Project, sid: int) -> ShareLink:
    s = db.get(ShareLink, sid)
    if not s or s.project_id != project.id:
        raise HTTPException(404, "share link not found")
    return s


@router.patch("/shares/{sid}")
def patch_share(sid: int, body: SharePatch, request: Request, project: Project = Depends(current_project),
                db: Session = Depends(get_db)):
    user = auth.require(request, db, project, "owner")
    s = _own(db, project, sid)
    if body.scope is not None:
        if body.scope not in SCOPES:
            raise HTTPException(400, f"scope must be one of {', '.join(SCOPES)}")
        s.scope = body.scope
    if body.title is not None and body.title.strip():
        s.title = body.title.strip()[:300]
    if body.days is not None:
        s.expires_at = now() + timedelta(days=body.days) if body.days > 0 else None
    if body.revoked is not None:
        s.revoked = body.revoked
    auth.log(db, project.id, user, "share.changed", f"Share link “{s.title}” is now {'revoked' if s.revoked else s.scope}", "share", sid)
    db.commit()
    return link_out(s)


@router.delete("/shares/{sid}")
def delete_share(sid: int, request: Request, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    user = auth.require(request, db, project, "owner")
    s = _own(db, project, sid)
    auth.log(db, project.id, user, "share.deleted", f"Share link “{s.title}” deleted", "share", sid)
    db.delete(s)
    db.commit()
    return {"deleted": sid}


class HtmlIn(BaseModel):
    title: str
    kind: str = "view"
    snapshot: Any = None


@router.post("/html", response_class=HTMLResponse)
def export_html(body: HtmlIn, project: Project = Depends(current_project)):
    """A downloadable HTML page for a snapshot, without sharing it."""
    return HTMLResponse(htmlexport.render(body.title, body.kind, body.snapshot, now().isoformat()))


# ---------------------------------------------------------------- public side

def _open(db: Session, request: Request, token: str) -> ShareLink:
    s = db.scalar(select(ShareLink).where(ShareLink.token == token))
    exp = aware(s.expires_at) if s else None
    if not s or s.revoked or (exp and exp < now()):
        raise HTTPException(404, "this link doesn't exist or is no longer shared")
    if s.scope == "private" and auth.enabled():
        if auth.role_of(db, auth.user_from_request(request, db), s.project_id) is None:
            raise HTTPException(404, "this link doesn't exist or is no longer shared")
    return s


@public.get("/gallery")
def gallery(db: Session = Depends(get_db)):
    """Everything shared with scope=public, newest first. No snapshots, just what's needed to list and open them."""
    rows = db.scalars(select(ShareLink).where(ShareLink.scope == "public", ShareLink.revoked.is_(False))
                      .order_by(ShareLink.id.desc()))
    return [link_out(s) for s in rows if link_out(s, False)["state"] == "active"]


@public.get("/{token}")
def view_share(token: str, request: Request, db: Session = Depends(get_db)):
    s = _open(db, request, token)
    if not demo.is_demo():
        s.views += 1
        db.commit()
    return {"title": s.title, "kind": s.kind, "scope": s.scope, "snapshot": json.loads(s.snapshot or "null"),
            "created_at": iso(s.created_at), "created_by": s.created_by_name or "Local user", "route": s.route}


@public.get("/{token}/html", response_class=HTMLResponse)
def share_html(token: str, request: Request, db: Session = Depends(get_db)):
    s = _open(db, request, token)
    return HTMLResponse(htmlexport.render(s.title, s.kind, json.loads(s.snapshot or "null"), iso(s.created_at)),
                        headers={"Content-Disposition": f'inline; filename="{s.kind}-{s.id}.html"'})
