"""Who is calling, and what may they do.

Canon is single-user and local by default: nothing here runs unless multi-user mode is on (CANON_AUTH=1 in the
environment, or switched on from the Members & sharing page, which saves the setting). Then every /api request needs
`Authorization: Bearer <token>`, and project routes are checked against the caller's role in that project:

    viewer  read
    editor  read + write
    owner   + members, invites, sharing, sync, rename / archive / delete the project, autopilot

Admins (the first user, and anyone they promote) are implicit owners of every project and may change settings.
Tokens are random and shown once; only their sha256 is stored.
"""
from __future__ import annotations

import hashlib
import re
import secrets
from datetime import timedelta

from fastapi import HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ... import demo
from ... import db as dbmod
from ...integrations import config
from ..projects import Project
from .models import RANK, ActivityEvent, ProjectMember, User, aware, now

LOCAL_HOSTS = {"127.0.0.1", "::1", "localhost"}
# GETs that work without a token even in multi-user mode (status, public share pages, the sign-in helpers).
PUBLIC_GET = re.compile(r"^/api/(health|meta|collab/status|collab/me|share(/.*)?)$")
PUBLIC_POST = {"/api/collab/bootstrap", "/api/collab/join"}
SAFE = {"GET", "HEAD", "OPTIONS"}
OWNER_ONLY = re.compile(r"^/api/projects/\d+$")  # PATCH (rename, archive, autopilot) and DELETE


def enabled() -> bool:
    return not demo.is_demo() and config.get_bool("CANON_AUTH")


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_token(prefix: str = "cnu_") -> str:
    return prefix + secrets.token_urlsafe(32)


def is_local(request: Request) -> bool:
    h = request.headers
    if h.get("x-forwarded-for") or h.get("x-real-ip"):  # behind a proxy: the peer address says nothing
        return False
    return bool(request.client) and request.client.host in LOCAL_HOSTS


def bearer(request: Request) -> str | None:
    v = request.headers.get("authorization", "")
    return v[7:].strip() if v.lower().startswith("bearer ") and v[7:].strip() else None


def user_from_request(request: Request, db: Session) -> User | None:
    if hasattr(request.state, "collab_user"):
        return request.state.collab_user
    tok = bearer(request)
    u = db.scalar(select(User).where(User.token_hash == hash_token(tok))) if tok else None
    if u and (u.last_seen is None or now() - aware(u.last_seen) > timedelta(seconds=60)):
        u.last_seen = now()
        db.commit()
    request.state.collab_user = u
    return u


def role_of(db: Session, user: User | None, project_id: int) -> str | None:
    if user is None:
        return None
    if user.is_admin:
        return "owner"
    m = db.scalar(select(ProjectMember).where(ProjectMember.project_id == project_id, ProjectMember.user_id == user.id))
    return m.role if m else None


def can_write_somewhere(db: Session, user: User) -> bool:
    if user.is_admin:
        return True
    return db.scalar(select(ProjectMember.id).where(ProjectMember.user_id == user.id,
                                                    ProjectMember.role.in_(("editor", "owner"))).limit(1)) is not None


def require(request: Request, db: Session, project: Project, need: str) -> User | None:
    """Raise 401/403 unless the caller has at least role `need` in the project. No-op in single-user mode."""
    if not enabled():
        return None
    user = user_from_request(request, db)
    if user is None:
        raise HTTPException(401, "sign in required: send your access token as a bearer token")
    role = role_of(db, user, project.id)
    if role is None:
        raise HTTPException(403, "you are not a member of this project")
    if RANK[role] < RANK[need]:
        raise HTTPException(403, f"this needs the {need} role; you are a {role}")
    return user


def require_admin(request: Request, db: Session) -> User | None:
    if not enabled():
        return None
    user = user_from_request(request, db)
    if user is None:
        raise HTTPException(401, "sign in required: send your access token as a bearer token")
    if not user.is_admin:
        raise HTTPException(403, "only an administrator can do this")
    return user


def access_checker(request: Request, db: Session, project: Project, write: bool):
    """Installed with projects.set_access_checker."""
    if not enabled():
        return
    need = "viewer"
    if write:
        need = "owner" if (request.method in ("PATCH", "DELETE") and OWNER_ONLY.match(request.url.path)) else "editor"
    require(request, db, project, need)


def log(db: Session, project_id: int, user: User | None, action: str, summary: str, entity: str = "",
        entity_id="") -> None:
    db.add(ActivityEvent(project_id=project_id, user_id=user.id if user else None,
                         user_name=user.name if user else "Local user", action=action, entity=entity,
                         entity_id=str(entity_id), summary=summary[:500]))


def claim_orphans(db: Session, user: User, after_id: int | None = None):
    """Projects nobody belongs to become the user's: all of them at bootstrap; otherwise only those made by the
    request (id > after_id), so projects left memberless while multi-user mode was off don't go to whoever creates next."""
    owned = select(ProjectMember.project_id).distinct()
    q = select(Project).where(~Project.id.in_(owned))
    if after_id is not None:
        q = q.where(Project.id > after_id)
    for p in db.scalars(q):
        db.add(ProjectMember(project_id=p.id, user_id=user.id, role="owner"))
        log(db, p.id, user, "project.claimed", f"{user.name} became the owner of {p.name}")
    db.commit()


def _guard(request: Request) -> tuple[int, str] | None:
    """(status, message) when the request is refused. Otherwise the caller is left on request.state."""
    path, method = request.url.path, request.method
    if method == "OPTIONS" or not path.startswith("/api"):
        return None
    if (method in ("GET", "HEAD") and PUBLIC_GET.match(path)) or (method == "POST" and path in PUBLIC_POST):
        return None
    with dbmod.SessionLocal() as db:
        user = user_from_request(request, db)
        if user is None:
            return 401, "sign in required: send your access token as a bearer token"
        if path.startswith("/api/integrations") and not user.is_admin:
            return 403, "only an administrator can read or change settings"
        if method not in SAFE:
            if path == "/api/projects/import" and not user.is_admin:
                return 403, "only an administrator can import a project"
            if path != "/api/collab/me/token" and not can_write_somewhere(db, user):
                return 403, "you need the editor role in at least one project to make changes"
    return None


CLAIMING = re.compile(r"^/api/(projects|projects/import|projects/\d+/duplicate|sync/receive|collab/folder/import)$")


async def middleware(request: Request, call_next):
    if not enabled():
        return await call_next(request)
    refused = await run_in_threadpool(_guard, request)
    if refused:
        return JSONResponse({"detail": refused[1]}, status_code=refused[0],
                            headers={"WWW-Authenticate": "Bearer"} if refused[0] == 401 else None)
    claiming = request.method == "POST" and CLAIMING.match(request.url.path)
    before = await run_in_threadpool(_max_project_id) if claiming else None
    resp = await call_next(request)
    user = getattr(request.state, "collab_user", None)
    if user and claiming and resp.status_code < 400:
        await run_in_threadpool(_claim, user.id, before)
    return resp


def _max_project_id() -> int:
    with dbmod.SessionLocal() as db:
        return db.scalar(select(func.max(Project.id))) or 0


def _claim(uid: int, after_id: int | None = None):
    with dbmod.SessionLocal() as db:
        u = db.get(User, uid)
        if u:
            claim_orphans(db, u, after_id)
