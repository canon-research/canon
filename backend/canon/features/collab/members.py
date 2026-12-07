"""Mode status, bootstrap, who-am-I, members, invites and joining."""
from __future__ import annotations

from datetime import timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ... import demo
from ...deps import get_db
from ...integrations import config
from ..projects import Project, current_project, project_from_request
from . import auth
from .models import RANK, ROLES, Invite, ProjectMember, User, aware, iso, now

router = APIRouter(prefix="/api/collab", tags=["collab"])


def user_out(u: User) -> dict:
    return {"id": u.id, "name": u.name, "email": u.email, "is_admin": u.is_admin,
            "created_at": iso(u.created_at), "last_seen": iso(u.last_seen)}


def _users(db: Session) -> int:
    return db.scalar(select(func.count()).select_from(User)) or 0


def _multi_only():
    if not auth.enabled():
        raise HTTPException(400, "multi-user mode is off: enable it first on the Members & sharing page")


@router.get("/status")
def status(request: Request, db: Session = Depends(get_db)):
    n = _users(db)
    return {"mode": "multi" if auth.enabled() else "single", "auth_enabled": auth.enabled(),
            "forced_by_env": config.from_env("CANON_AUTH"), "users": n, "demo": demo.is_demo(),
            "can_bootstrap": n == 0 and auth.is_local(request) and not demo.is_demo(),
            "roles": list(ROLES)}


class BootstrapIn(BaseModel):
    name: str
    email: str = ""


@router.post("/bootstrap")
def bootstrap(body: BootstrapIn, request: Request, db: Session = Depends(get_db)):
    """Turn on multi-user mode: create the first user (the administrator, owner of every project).
    Works once, only while no users exist, and only from this machine."""
    if demo.is_demo():
        raise HTTPException(403, demo.MESSAGE)
    if _users(db):
        raise HTTPException(409, "multi-user mode has already been set up")
    if not auth.is_local(request):
        raise HTTPException(403, "the first user can only be created from the machine Canon runs on (localhost)")
    name = body.name.strip()
    if not name:
        raise HTTPException(400, "your name is needed")
    token = auth.new_token()
    u = User(name=name[:120], email=body.email.strip()[:200], is_admin=True, token_hash=auth.hash_token(token))
    db.add(u)
    db.commit()  # config.save uses its own session: don't hold a write lock across it
    config.save({"CANON_AUTH": "1"})
    auth.claim_orphans(db, u)
    pid = project_from_request(request, db).id
    auth.log(db, pid, u, "auth.enabled", f"Multi-user mode switched on by {u.name}")
    db.commit()
    return {"token": token, "user": user_out(u), "auth_enabled": auth.enabled(),
            "note": "Save this token now: it is shown once. The browser you are using has it after you press Use this token."}


@router.post("/disable")
def disable(request: Request, db: Session = Depends(get_db)):
    """Back to single-user mode. Users and memberships are kept, in case you switch it on again."""
    auth.require_admin(request, db)
    if config.from_env("CANON_AUTH") and config.get_bool("CANON_AUTH"):
        raise HTTPException(409, "CANON_AUTH=1 is set in the environment; unset it and restart Canon to leave multi-user mode")
    config.save({"CANON_AUTH": "0"})
    return status(request, db)


@router.get("/me")
def me(request: Request, db: Session = Depends(get_db)):
    p = project_from_request(request, db)
    if not auth.enabled():
        return {"auth_enabled": False, "signed_in": True, "user": None, "role": "owner", "project_id": p.id}
    u = auth.user_from_request(request, db)
    return {"auth_enabled": True, "signed_in": u is not None, "user": user_out(u) if u else None,
            "role": auth.role_of(db, u, p.id), "project_id": p.id}


@router.post("/me/token")
def rotate_token(request: Request, db: Session = Depends(get_db)):
    """Replace your access token (the old one stops working). The new one is shown once."""
    _multi_only()
    u = auth.user_from_request(request, db)
    if not u:
        raise HTTPException(401, "sign in required")
    token = auth.new_token()
    db.get(User, u.id).token_hash = auth.hash_token(token)  # `u` belongs to the middleware's session
    db.commit()
    return {"token": token}


@router.get("/users")
def users(request: Request, db: Session = Depends(get_db)):
    auth.require_admin(request, db)
    return [user_out(u) for u in db.scalars(select(User).order_by(User.id))]


# ---------------------------------------------------------------- members

def _member_out(m: ProjectMember, u: User) -> dict:
    return {**user_out(u), "user_id": u.id, "role": m.role, "added_at": iso(m.added_at)}


@router.get("/members")
def members(project: Project = Depends(current_project), db: Session = Depends(get_db)):
    if not auth.enabled():
        return []
    rows = db.execute(select(ProjectMember, User).join(User, User.id == ProjectMember.user_id)
                      .where(ProjectMember.project_id == project.id).order_by(ProjectMember.id)).all()
    return [_member_out(m, u) for m, u in rows]


class RoleIn(BaseModel):
    role: str


def _check_role(role: str):
    if role not in ROLES:
        raise HTTPException(400, f"role must be one of {', '.join(ROLES)}")


def _owners(db: Session, pid: int) -> int:
    return db.scalar(select(func.count()).select_from(ProjectMember)
                     .where(ProjectMember.project_id == pid, ProjectMember.role == "owner")) or 0


@router.put("/members/{uid}")
def set_role(uid: int, body: RoleIn, request: Request, project: Project = Depends(current_project),
             db: Session = Depends(get_db)):
    _multi_only()
    actor = auth.require(request, db, project, "owner")
    _check_role(body.role)
    u = db.get(User, uid)
    if not u:
        raise HTTPException(404, "user not found")
    m = db.scalar(select(ProjectMember).where(ProjectMember.project_id == project.id, ProjectMember.user_id == uid))
    if m is None:
        m = ProjectMember(project_id=project.id, user_id=uid, role=body.role)
        db.add(m)
    else:
        if m.role == "owner" and body.role != "owner" and _owners(db, project.id) <= 1:
            raise HTTPException(400, "a project needs at least one owner")
        m.role = body.role
    auth.log(db, project.id, actor, "member.role", f"{u.name} is now {body.role}", "user", uid)
    db.commit()
    return _member_out(m, u)


@router.delete("/members/{uid}")
def remove_member(uid: int, request: Request, project: Project = Depends(current_project),
                  db: Session = Depends(get_db)):
    _multi_only()
    actor = auth.require(request, db, project, "owner")
    m = db.scalar(select(ProjectMember).where(ProjectMember.project_id == project.id, ProjectMember.user_id == uid))
    if not m:
        raise HTTPException(404, "not a member")
    if m.role == "owner" and _owners(db, project.id) <= 1:
        raise HTTPException(400, "a project needs at least one owner")
    u = db.get(User, uid)
    db.delete(m)
    auth.log(db, project.id, actor, "member.removed", f"{u.name if u else uid} was removed", "user", uid)
    db.commit()
    return {"removed": uid}


# ---------------------------------------------------------------- invites and joining

class InviteIn(BaseModel):
    role: str = "viewer"
    days: int = 7
    note: str = ""


def _invite_out(i: Invite, db: Session) -> dict:
    used = db.get(User, i.used_by) if i.used_by else None
    exp = aware(i.expires_at)
    state = "revoked" if i.revoked else "used" if i.used_by else "expired" if exp and exp < now() else "open"
    return {"id": i.id, "role": i.role, "note": i.note, "state": state, "created_at": iso(i.created_at),
            "expires_at": iso(i.expires_at), "used_by": used.name if used else None}


@router.post("/invites")
def create_invite(body: InviteIn, request: Request, project: Project = Depends(current_project),
                  db: Session = Depends(get_db)):
    """Make a single-use invitation. The raw token is in this response only; the link is `#/join?token=<token>`."""
    _multi_only()
    actor = auth.require(request, db, project, "owner")
    _check_role(body.role)
    token = auth.new_token("cni_")
    inv = Invite(project_id=project.id, role=body.role, token_hash=auth.hash_token(token), note=body.note[:200],
                 created_by=actor.id if actor else None,
                 expires_at=now() + timedelta(days=max(1, min(body.days, 90))))
    db.add(inv)
    auth.log(db, project.id, actor, "invite.created", f"Invitation as {body.role}", "invite")
    db.commit()
    return {**_invite_out(inv, db), "token": token, "link": f"#/join?token={token}"}


@router.get("/invites")
def invites(request: Request, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    if not auth.enabled():
        return []
    auth.require(request, db, project, "owner")
    return [_invite_out(i, db) for i in db.scalars(select(Invite).where(Invite.project_id == project.id)
                                                   .order_by(Invite.id.desc()))]


@router.delete("/invites/{iid}")
def revoke_invite(iid: int, request: Request, project: Project = Depends(current_project),
                  db: Session = Depends(get_db)):
    actor = auth.require(request, db, project, "owner")
    i = db.get(Invite, iid)
    if not i or i.project_id != project.id:
        raise HTTPException(404, "invitation not found")
    i.revoked = True
    auth.log(db, project.id, actor, "invite.revoked", "Invitation revoked", "invite", iid)
    db.commit()
    return _invite_out(i, db)


class JoinIn(BaseModel):
    token: str
    name: str = ""
    email: str = ""


@router.post("/join")
def join(body: JoinIn, request: Request, db: Session = Depends(get_db)):
    """Use an invitation: creates your account (or adds the project to the one you are signed in with) and returns
    your access token once."""
    _multi_only()
    inv = db.scalar(select(Invite).where(Invite.token_hash == auth.hash_token(body.token.strip())))
    if not inv or inv.revoked or inv.used_by:
        raise HTTPException(400, "this invitation is not valid any more")
    if inv.expires_at and aware(inv.expires_at) < now():
        raise HTTPException(400, "this invitation has expired")
    token = None
    u = auth.user_from_request(request, db)
    if u is None:
        name = body.name.strip()
        if not name:
            raise HTTPException(400, "tell us your name to join")
        token = auth.new_token()
        u = User(name=name[:120], email=body.email.strip()[:200], token_hash=auth.hash_token(token))
        db.add(u)
        db.flush()
    m = db.scalar(select(ProjectMember).where(ProjectMember.project_id == inv.project_id, ProjectMember.user_id == u.id))
    if m is None:
        db.add(ProjectMember(project_id=inv.project_id, user_id=u.id, role=inv.role))
    elif RANK[inv.role] > RANK[m.role]:
        m.role = inv.role
    inv.used_by, inv.used_at = u.id, now()
    auth.log(db, inv.project_id, u, "member.joined", f"{u.name} joined as {inv.role}", "user", u.id)
    db.commit()
    p = db.get(Project, inv.project_id)
    return {"token": token, "user": user_out(u), "role": inv.role, "project": {"id": p.id, "name": p.name}}


@router.get("/activity")
def activity(limit: int = 50, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    from .models import ActivityEvent

    rows = db.scalars(select(ActivityEvent).where(ActivityEvent.project_id == project.id)
                      .order_by(ActivityEvent.id.desc()).limit(max(1, min(limit, 200))))
    return [{"id": a.id, "user": a.user_name, "action": a.action, "entity": a.entity, "entity_id": a.entity_id,
             "summary": a.summary, "at": iso(a.at)} for a in rows]
