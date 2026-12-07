"""Local-first sync: Canon works alone; a project can optionally be mirrored to another Canon server or a folder.

Every project gets an identity (`collab_uids`) the first time it is synced. Sending a project to a server (or reading
it from a folder) that already holds a project with the same identity REPLACES that project's data, keeping its id,
name, members and share links; otherwise it is imported as a new project. It is whole-project, last-write-wins: the
Sync page says so before you pull or push. All outbound requests go through `canon.integrations.http`, so offline
mode and the demo switch work.
"""
from __future__ import annotations

import json
import re
import uuid
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from ...db import Base
from ...deps import get_db
from ...integrations import http as ihttp
from ..projects import Project, current_project, export_project_data, import_project_data
from . import auth
from .models import ProjectUid, SyncRemote, iso, now

router = APIRouter(prefix="/api/collab", tags=["collab"])
wire = APIRouter(prefix="/api/sync", tags=["collab"])  # what a remote Canon server calls on this one
SUFFIX = ".canon-project.json"
KEEP = {"projects", "proposals"}  # tables whose rows are not replaced by a sync


def ensure_uid(db: Session, project: Project) -> str:
    row = db.get(ProjectUid, project.id)
    if not row:
        row = ProjectUid(project_id=project.id, uid=uuid.uuid4().hex)
        db.add(row)
        db.flush()
    return row.uid


def find_by_uid(db: Session, uid: str) -> Project | None:
    row = db.scalar(select(ProjectUid).where(ProjectUid.uid == uid))
    return db.get(Project, row.project_id) if row else None


def package(db: Session, project: Project, corpus: bool = True) -> dict:
    uid = ensure_uid(db, project)
    db.commit()
    data = export_project_data(db, project, corpus=corpus)
    data["sync_uid"] = uid
    return data


def replace_project(db: Session, project: Project, data: dict):
    """Swap the project's data for what's in `data`, keeping the project row (id, name, members, share links)."""
    new, _ = import_project_data(db, data)  # a scratch project; raises 400 on a bad file before anything is touched
    try:
        tables = [t for t in Base.metadata.sorted_tables
                  if "project_id" in t.c and t.name not in KEEP and (not t.name.startswith("collab_") or t.name == "collab_comments")]
        for t in reversed(tables):
            db.execute(delete(t).where(t.c.project_id == project.id))
        for t in tables:
            db.execute(update(t).where(t.c.project_id == new.id).values(project_id=project.id))
        meta = data.get("project") or {}
        project.description = meta.get("description", project.description)
        project.color = meta.get("color") or project.color
        project.settings = json.dumps(meta.get("settings") or {})
        project.updated_at = now()
        db.flush()
        db.expire_all()
        db.delete(db.get(Project, new.id))
        db.commit()
    except Exception:
        db.rollback()
        raise


def receive(db: Session, request: Request, data: dict, name: str | None = None) -> dict:
    """Apply a project sent by a remote Canon or read from a folder: replace the one with the same identity, or import."""
    uid = data.get("sync_uid")
    existing = find_by_uid(db, uid) if isinstance(uid, str) and uid else None
    if existing:
        user = auth.require(request, db, existing, "owner")
        replace_project(db, existing, data)
        auth.log(db, existing.id, user, "sync.received", "Project data replaced from a sync", "project", existing.id)
        db.commit()
        return {"project_id": existing.id, "created": False}
    auth.require_admin(request, db)  # a new project is an import, which is admin-only (as /api/projects/import)
    p, report = import_project_data(db, data, name)
    if isinstance(uid, str) and uid:
        db.add(ProjectUid(project_id=p.id, uid=uid))
    auth.log(db, p.id, auth.user_from_request(request, db) if auth.enabled() else None, "sync.received",
             "Project imported from a sync", "project", p.id)
    db.commit()
    return {"project_id": p.id, "created": True, "report": report}


class ReceiveIn(BaseModel):
    data: dict
    name: Optional[str] = None


@wire.post("/receive")
def receive_route(body: ReceiveIn, request: Request, db: Session = Depends(get_db)):
    return receive(db, request, body.data, body.name)


@wire.get("/export")
def export_route(uid: str, request: Request, corpus: bool = True, db: Session = Depends(get_db)):
    p = find_by_uid(db, uid)
    if not p:
        raise HTTPException(404, "no project here has that sync identity")
    auth.require(request, db, p, "viewer")
    return package(db, p, corpus)


# ---------------------------------------------------------------- remotes

def remote_out(r: SyncRemote) -> dict:
    return {"id": r.id, "name": r.name, "base_url": r.base_url, "token_set": bool(r.token), "corpus": r.corpus,
            "last_pushed_at": iso(r.last_pushed_at), "last_pulled_at": iso(r.last_pulled_at), "status": r.status,
            "last_error": r.last_error}


class RemoteIn(BaseModel):
    name: str = ""
    base_url: str
    token: str = ""
    corpus: bool = True


def _url(raw: str) -> str:
    u = urlparse(raw.strip())
    if u.scheme not in ("http", "https") or not u.netloc:
        raise HTTPException(400, "the address should look like https://canon.example.org")
    return f"{u.scheme}://{u.netloc}{u.path.rstrip('/')}"


@router.get("/sync")
def list_remotes(request: Request, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    if auth.enabled():
        auth.require(request, db, project, "owner")
    return [remote_out(r) for r in db.scalars(select(SyncRemote).where(SyncRemote.project_id == project.id).order_by(SyncRemote.id))]


@router.post("/sync")
def add_remote(body: RemoteIn, request: Request, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    user = auth.require(request, db, project, "owner")
    url = _url(body.base_url)
    r = SyncRemote(project_id=project.id, name=body.name.strip()[:120] or urlparse(url).netloc, base_url=url,
                   token=body.token.strip(), corpus=body.corpus)
    db.add(r)
    auth.log(db, project.id, user, "sync.remote_added", f"Sync remote {r.name} added", "sync")
    db.commit()
    return remote_out(r)


@router.delete("/sync/{rid}")
def delete_remote(rid: int, request: Request, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    auth.require(request, db, project, "owner")
    r = _remote(db, project, rid)
    db.delete(r)
    db.commit()
    return {"deleted": rid}


def _remote(db: Session, project: Project, rid: int) -> SyncRemote:
    r = db.get(SyncRemote, rid)
    if not r or r.project_id != project.id:
        raise HTTPException(404, "sync remote not found")
    return r


def _call(db: Session, r: SyncRemote, method: str, path: str, **kw):
    headers = {"Authorization": f"Bearer {r.token}"} if r.token else {}
    try:
        resp = ihttp.request("collab-sync", method, r.base_url + path, headers=headers, cache=False, min_interval=0,
                             retries=1, timeout=300, accept_status=(400, 401, 403, 404, 409, 413, 422), **kw)
    except ihttp.IntegrationError as e:
        _fail(db, r, str(e))
        raise HTTPException(503 if isinstance(e, ihttp.Offline) else 502, str(e))
    if not resp.ok:
        try:
            detail = resp.json().get("detail", "")
        except Exception:
            detail = ""
        msg = f"the other server answered {resp.status_code}" + (f": {detail}" if isinstance(detail, str) and detail else "")
        _fail(db, r, msg)
        raise HTTPException(502, msg)
    return resp.json()


def _fail(db: Session, r: SyncRemote, msg: str):
    r.status, r.last_error = "error", msg[:500]
    db.commit()


class SyncIn(BaseModel):
    confirm: bool = False  # pull overwrites this project's data; the caller has to say it knows


@router.post("/sync/{rid}/push")
def push(rid: int, request: Request, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    user = auth.require(request, db, project, "owner")
    r = _remote(db, project, rid)
    out = _call(db, r, "POST", "/api/sync/receive", json_body={"data": package(db, project, r.corpus)})
    r.last_pushed_at, r.status, r.last_error = now(), "ok", ""
    auth.log(db, project.id, user, "sync.pushed", f"Pushed to {r.name}", "sync", rid)
    db.commit()
    return {**remote_out(r), "remote_project_id": out.get("project_id"), "created_remote": out.get("created")}


@router.post("/sync/{rid}/pull")
def pull(rid: int, body: SyncIn, request: Request, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    user = auth.require(request, db, project, "owner")
    if not body.confirm:
        raise HTTPException(400, "pulling replaces this project's data with the other server's; confirm to go on")
    r = _remote(db, project, rid)
    uid = ensure_uid(db, project)
    db.commit()
    data = _call(db, r, "GET", "/api/sync/export", params={"uid": uid, "corpus": str(r.corpus).lower()})
    data["sync_uid"] = uid
    pid, rid_ = project.id, r.id
    replace_project(db, project, data)
    r = db.get(SyncRemote, rid_)
    r.last_pulled_at, r.status, r.last_error = now(), "ok", ""
    auth.log(db, pid, user, "sync.pulled", f"Pulled from {r.name}", "sync", rid_)
    db.commit()
    return remote_out(r)


# ---------------------------------------------------------------- folders (Dropbox, Syncthing, a USB stick)

class FolderIn(BaseModel):
    path: str
    corpus: bool = True


def _folder(path: str) -> Path:
    if not path.strip():
        raise HTTPException(400, "give a folder path on the machine Canon runs on")
    return Path(path).expanduser()


@router.post("/folder/export")
def folder_export(body: FolderIn, request: Request, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    user = auth.require(request, db, project, "owner")
    auth.require_admin(request, db)  # writes to the server's disk
    folder = _folder(body.path)
    data = package(db, project, body.corpus)
    slug = re.sub(r"[^a-z0-9]+", "-", project.name.lower()).strip("-") or "project"
    target = folder / f"{slug}-{data['sync_uid'][:8]}{SUFFIX}"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except OSError as e:
        raise HTTPException(400, f"couldn't write there: {e.strerror or e}")
    auth.log(db, project.id, user, "sync.folder_export", f"Exported to a folder as {target.name}", "sync")
    db.commit()
    return {"file": str(target), "bytes": target.stat().st_size}


@router.post("/folder/import")
def folder_import(body: FolderIn, request: Request, db: Session = Depends(get_db)):
    """Read every *.canon-project.json in a folder (or one file): matching projects are replaced, others imported."""
    auth.require_admin(request, db)
    p = _folder(body.path)
    files = sorted(p.glob(f"*{SUFFIX}")) if p.is_dir() else [p] if p.is_file() else []
    if not files:
        raise HTTPException(404, f"no {SUFFIX} files found there")
    out = []
    for f in files:
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
            out.append({"file": f.name, **receive(db, request, data)})
        except HTTPException as e:
            out.append({"file": f.name, "error": e.detail})
        except (OSError, ValueError) as e:
            out.append({"file": f.name, "error": f"couldn't read it: {e}"})
    return {"results": out}
