"""Projects (DESIGN.md §3.1): the unit of work. A project scopes its thinkers and everything built on them —
engagement judgments, schools, hypotheses, memos, saved views, triage runs and so on.

The corpus itself (held texts, persons, citation events) is shared: one thinker can sit in several projects, so
nothing is copied when a thinker is added to a second project or a project is duplicated.

Which project a request works in comes from the `X-Canon-Project` header (or a `project` query parameter); without
one, the default project is used. Collaboration (roles) plugs in with `set_access_checker`.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Callable, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, delete, func, select
from sqlalchemy.orm import Mapped, Session, mapped_column

from ...db import Base
from ...deps import get_db
from ...models import CitationEvent, TextChunk, Thinker, Work

ORDER = 0
DEFAULT_NAME = "My research"
FORMAT = "canon-project/1"
COLORS = ["#6ea8fe", "#5fbf7f", "#e0b04a", "#c792ea", "#e06c6c", "#4fd1c5", "#f78c6c", "#a3be8c"]


def now():
    return datetime.now(timezone.utc)


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    color: Mapped[str] = mapped_column(String(20), default=COLORS[0])
    starred: Mapped[bool] = mapped_column(Boolean, default=False)
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    autopilot: Mapped[bool] = mapped_column(Boolean, default=False)  # AI changes apply without review
    settings: Mapped[str] = mapped_column(Text, default="{}")  # JSON: per-project options (AI budget, schema…)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)

    def get_settings(self) -> dict:
        try:
            return json.loads(self.settings or "{}")
        except ValueError:
            return {}


class ProjectThinker(Base):
    __tablename__ = "project_thinkers"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    thinker_id: Mapped[int] = mapped_column(ForeignKey("thinkers.id", ondelete="CASCADE"), index=True)
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    __table_args__ = (UniqueConstraint("project_id", "thinker_id"),)


class SavedView(Base):
    """A saved, named place in the app: a route plus its filter state (a saved search, a filtered universe…)."""
    __tablename__ = "saved_views"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(30), default="view")  # view | search | universe | triage | …
    route: Mapped[str] = mapped_column(Text)  # hash route, e.g. "#/thinker/1/universe"
    state: Mapped[str] = mapped_column(Text, default="{}")  # JSON filter state
    starred: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Star(Base):
    """A starred item inside a project (person, work, thinker, school…)."""
    __tablename__ = "stars"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    entity: Mapped[str] = mapped_column(String(30))
    entity_id: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    __table_args__ = (UniqueConstraint("project_id", "entity", "entity_id"),)


# ---------------------------------------------------------------- resolution and access

def ensure_default_project(db: Session) -> Project:
    """Make sure one default project exists, and that every thinker belongs to at least one project."""
    p = db.scalar(select(Project).where(Project.is_default.is_(True)).limit(1))
    if not p:
        p = db.scalar(select(Project).order_by(Project.id).limit(1))
        if p:
            p.is_default = True
        else:
            p = Project(name=DEFAULT_NAME, is_default=True, description="Your first project.")
            db.add(p)
        db.flush()
    orphans = db.scalars(select(Thinker.id).where(~Thinker.id.in_(select(ProjectThinker.thinker_id)))).all()
    for tid in orphans:
        db.add(ProjectThinker(project_id=p.id, thinker_id=tid))
    db.commit()
    return p


AccessChecker = Callable[[Request, Session, Project, bool], None]
_access_checker: AccessChecker | None = None


def set_access_checker(fn: AccessChecker | None):
    """Collaboration installs a checker that raises HTTPException(403) when the caller lacks a role."""
    global _access_checker
    _access_checker = fn


def project_from_request(request: Request, db: Session) -> Project:
    raw = request.headers.get("x-canon-project") or request.query_params.get("project")
    p = None
    if raw and raw.isdigit():
        p = db.get(Project, int(raw))
    if p is None:
        p = db.scalar(select(Project).where(Project.is_default.is_(True)).limit(1)) or ensure_default_project(db)
    if p.is_default:
        adopt_orphans(db, p)
    return p


def adopt_orphans(db: Session, p: Project):
    """Thinkers ingested outside a request (CLI, MCP, scripts) join the default project."""
    orphans = db.scalars(select(Thinker.id).where(~Thinker.id.in_(select(ProjectThinker.thinker_id)))).all()
    if orphans:
        from ... import demo

        if demo.is_demo():
            return
        for tid in orphans:
            db.add(ProjectThinker(project_id=p.id, thinker_id=tid))
        db.commit()


def current_project(request: Request, db: Session = Depends(get_db)) -> Project:
    """FastAPI dependency: the project this request works in (access-checked)."""
    p = project_from_request(request, db)
    if _access_checker:
        _access_checker(request, db, p, request.method not in ("GET", "HEAD", "OPTIONS"))
    return p


def thinker_ids(db: Session, project_id: int) -> list[int]:
    return list(db.scalars(select(ProjectThinker.thinker_id).where(ProjectThinker.project_id == project_id)))


def add_thinkers(db: Session, project_id: int, ids) -> int:
    have = set(thinker_ids(db, project_id))
    n = 0
    for tid in ids:
        if tid not in have:
            db.add(ProjectThinker(project_id=project_id, thinker_id=tid))
            have.add(tid)
            n += 1
    db.flush()
    return n


def require_thinker(db: Session, project: Project, tid: int) -> Thinker:
    t = db.get(Thinker, tid)
    if not t or tid not in thinker_ids(db, project.id):
        raise HTTPException(404, "thinker not found in this project")
    return t


def get_setting(project: Project, key: str, default: Any = None) -> Any:
    return project.get_settings().get(key, default)


# ---------------------------------------------------------------- API

router = APIRouter(prefix="/api", tags=["projects"])


def project_out(db: Session, p: Project) -> dict:
    tids = thinker_ids(db, p.id)
    works = db.scalar(select(func.count()).select_from(Work).where(Work.thinker_id.in_(tids))) if tids else 0
    return {"id": p.id, "name": p.name, "description": p.description, "color": p.color, "starred": p.starred,
            "archived": p.archived, "is_default": p.is_default, "autopilot": p.autopilot,
            "settings": p.get_settings(), "thinkers": len(tids), "works": works,
            "created_at": p.created_at.isoformat() if p.created_at else None,
            "updated_at": p.updated_at.isoformat() if p.updated_at else None}


class ProjectIn(BaseModel):
    name: str
    description: str = ""
    color: Optional[str] = None
    thinker_ids: list[int] = []


class ProjectPatch(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    color: Optional[str] = None
    starred: Optional[bool] = None
    archived: Optional[bool] = None
    autopilot: Optional[bool] = None
    is_default: Optional[bool] = None
    settings: Optional[dict] = None  # merged into existing settings; a null value removes a key


def _get(db: Session, pid: int, request: Request | None = None, write: bool = False) -> Project:
    p = db.get(Project, pid)
    if not p:
        raise HTTPException(404, "project not found")
    if request is not None and _access_checker:
        _access_checker(request, db, p, write)
    return p


@router.get("/projects")
def list_projects(request: Request, archived: bool = False, db: Session = Depends(get_db)):
    q = select(Project).order_by(Project.starred.desc(), Project.updated_at.desc())
    if not archived:
        q = q.where(Project.archived.is_(False))
    out = []
    for p in db.scalars(q):
        if _access_checker:
            try:
                _access_checker(request, db, p, False)
            except HTTPException:
                continue
        out.append(project_out(db, p))
    return out


@router.get("/projects/current")
def get_current(p: Project = Depends(current_project), db: Session = Depends(get_db)):
    return project_out(db, p)


@router.post("/projects")
def create_project(body: ProjectIn, db: Session = Depends(get_db)):
    name = body.name.strip()
    if not name:
        raise HTTPException(400, "a project needs a name")
    n = db.scalar(select(func.count()).select_from(Project)) or 0
    p = Project(name=name[:200], description=body.description, color=body.color or COLORS[n % len(COLORS)])
    db.add(p)
    db.flush()
    add_thinkers(db, p.id, [t for t in body.thinker_ids if db.get(Thinker, t)])
    db.commit()
    for _, fn in _hooks("on_project_created"):
        fn(db, p.id)
    db.commit()
    return project_out(db, p)


@router.get("/projects/{pid}")
def get_project(pid: int, request: Request, db: Session = Depends(get_db)):
    return project_out(db, _get(db, pid, request))


@router.patch("/projects/{pid}")
def patch_project(pid: int, body: ProjectPatch, request: Request, db: Session = Depends(get_db)):
    p = _get(db, pid, request, write=True)
    data = body.model_dump(exclude_unset=True)
    if "name" in data:
        if not (data["name"] or "").strip():
            raise HTTPException(400, "a project needs a name")
        p.name = data["name"].strip()[:200]
    for k in ("description", "color", "starred", "archived", "autopilot"):
        if k in data and data[k] is not None:
            setattr(p, k, data[k])
    if data.get("is_default"):
        for other in db.scalars(select(Project).where(Project.is_default.is_(True))):
            other.is_default = False
        p.is_default = True
        p.archived = False
    if p.archived and p.is_default:
        raise HTTPException(400, "the default project can't be archived; make another project the default first")
    if "settings" in data and data["settings"] is not None:
        s = p.get_settings()
        for k, v in data["settings"].items():
            if v is None:
                s.pop(k, None)
            else:
                s[k] = v
        p.settings = json.dumps(s)
    p.updated_at = now()
    db.commit()
    return project_out(db, p)


@router.delete("/projects/{pid}")
def delete_project(pid: int, request: Request, db: Session = Depends(get_db)):
    p = _get(db, pid, request, write=True)
    if p.is_default:
        raise HTTPException(400, "the default project can't be deleted; make another project the default first")
    for _, fn in _hooks("on_project_deleted"):
        fn(db, p.id)
    db.delete(p)
    db.commit()
    return {"deleted": pid}


@router.post("/projects/{pid}/thinkers/{tid}")
def add_thinker(pid: int, tid: int, request: Request, db: Session = Depends(get_db)):
    p = _get(db, pid, request, write=True)
    if not db.get(Thinker, tid):
        raise HTTPException(404, "thinker not found")
    add_thinkers(db, p.id, [tid])
    db.commit()
    return project_out(db, p)


@router.delete("/projects/{pid}/thinkers/{tid}")
def remove_thinker(pid: int, tid: int, request: Request, db: Session = Depends(get_db)):
    p = _get(db, pid, request, write=True)
    db.execute(delete(ProjectThinker).where(ProjectThinker.project_id == p.id, ProjectThinker.thinker_id == tid))
    db.commit()
    return project_out(db, p)


@router.get("/projects/{pid}/available-thinkers")
def available_thinkers(pid: int, request: Request, db: Session = Depends(get_db)):
    """Thinkers held in this Canon install that are not in the project yet (to add them without re-uploading)."""
    p = _get(db, pid, request)
    have = set(thinker_ids(db, p.id))
    return [{"id": t.id, "name": t.name} for t in db.scalars(select(Thinker).order_by(Thinker.name)) if t.id not in have]


# ---- export / import / duplicate

def _hooks(name: str):
    from .. import hooks

    return [(n, fn) for n, fn in hooks(name) if n != "projects"]


def export_project_data(db: Session, p: Project, corpus: bool = True) -> dict:
    from ...portable import Refs

    refs = Refs(db)
    tids = thinker_ids(db, p.id)
    out: dict[str, Any] = {
        "format": FORMAT, "exported_at": now().isoformat(),
        "project": {"name": p.name, "description": p.description, "color": p.color, "starred": p.starred,
                    "autopilot": p.autopilot, "settings": p.get_settings()},
        "thinkers": [refs.thinker(t) for t in tids],
        "views": [{"name": v.name, "kind": v.kind, "route": v.route, "state": json.loads(v.state or "{}"),
                   "starred": v.starred} for v in db.scalars(select(SavedView).where(SavedView.project_id == p.id))],
        "stars": [{"entity": s.entity, "ref": _star_ref(refs, s)} for s in
                  db.scalars(select(Star).where(Star.project_id == p.id))],
        "features": {},
    }
    if corpus:
        out["corpus"] = _export_corpus(db, tids)
    for name, fn in _hooks("export_project"):
        out["features"][name] = fn(db, p.id)
    return out


def _star_ref(refs, s: Star):
    if s.entity == "person":
        return refs.person(s.entity_id)
    if s.entity == "thinker":
        return refs.thinker(s.entity_id)
    if s.entity == "work":
        return refs.work(s.entity_id)
    if s.entity == "cited_work":
        return refs.cited_work(s.entity_id)
    return s.entity_id


def _export_corpus(db: Session, tids: list[int]) -> list[dict]:
    out = []
    for tid in tids:
        t = db.get(Thinker, tid)
        works = []
        for w in db.scalars(select(Work).where(Work.thinker_id == tid).order_by(Work.year, Work.id)):
            pages = [{"page": c.page, "printed": c.printed_page, "text": c.text} for c in
                     db.scalars(select(TextChunk).where(TextChunk.work_id == w.id).order_by(TextChunk.page))]
            decisions = [{"ext_key": e.ext_key, "status": e.status, "engagement": e.engagement} for e in
                         db.scalars(select(CitationEvent).where(CitationEvent.work_id == w.id,
                                                                CitationEvent.ext_key.is_not(None)))
                         if e.status != "auto" or e.engagement != "not_assessed"]
            works.append({"title": w.title, "year": w.year, "kind": w.kind, "filename": w.filename, "sha256": w.sha256,
                          "pages": pages, "decisions": decisions})
        out.append({"name": t.name, "works": works})
    return out


def _import_corpus(db: Session, corpus: list[dict], report: dict) -> dict[str, int]:
    from ...extract import Page
    from ...search import index_chunks
    from ...store import extract_work, get_thinker

    mapping: dict[str, int] = {}
    for tb in corpus or []:
        t = get_thinker(db, tb["name"])
        mapping[tb["name"]] = t.id
        for wd in tb.get("works", []):
            w = db.scalar(select(Work).where(Work.thinker_id == t.id, Work.sha256 == wd["sha256"]))
            if not w:
                w = Work(thinker_id=t.id, title=wd["title"][:500], year=wd.get("year"), kind=wd.get("kind") or "other",
                         filename=wd.get("filename") or "imported.txt", sha256=wd["sha256"], pages=len(wd["pages"]))
                db.add(w)
                db.flush()
                chunks = [TextChunk(work_id=w.id, page=pg["page"], printed_page=pg.get("printed"), text=pg["text"])
                          for pg in wd["pages"]]
                db.add_all(chunks)
                db.flush()
                index_chunks(db, chunks)
                pages = [Page(page=pg["page"], text=pg["text"], printed=pg.get("printed")) for pg in wd["pages"]]
                report["events"] += extract_work(db, w, pages, False)
                report["works_added"] += 1
            for d in wd.get("decisions", []):
                for e in db.scalars(select(CitationEvent).where(CitationEvent.work_id == w.id,
                                                                CitationEvent.ext_key == d["ext_key"])):
                    e.status, e.engagement = d.get("status", e.status), d.get("engagement", e.engagement)
    db.flush()
    return mapping


def import_project_data(db: Session, data: dict, name: str | None = None) -> tuple[Project, dict]:
    from ...portable import ImportCtx

    if data.get("format") != FORMAT:
        raise HTTPException(400, f"not a Canon project export (expected format {FORMAT})")
    meta = data.get("project") or {}
    report = {"works_added": 0, "events": 0, "thinkers": 0, "missing_thinkers": [], "warnings": []}
    mapping = _import_corpus(db, data.get("corpus") or [], report)
    p = Project(name=(name or meta.get("name") or "Imported project")[:200], description=meta.get("description", ""),
                color=meta.get("color") or COLORS[0], starred=bool(meta.get("starred")),
                autopilot=bool(meta.get("autopilot")), settings=json.dumps(meta.get("settings") or {}))
    db.add(p)
    db.flush()
    ctx = ImportCtx(db, mapping)
    tids = []
    for tname in data.get("thinkers") or []:
        tid = ctx.thinker(tname)
        if tid:
            tids.append(tid)
        else:
            report["missing_thinkers"].append(tname)
    report["thinkers"] = add_thinkers(db, p.id, tids)
    for v in data.get("views") or []:
        db.add(SavedView(project_id=p.id, name=v["name"], kind=v.get("kind", "view"), route=safe_route(v.get("route")),
                         state=json.dumps(v.get("state") or {}), starred=bool(v.get("starred"))))
    for s in data.get("stars") or []:
        ent, ref = s.get("entity"), s.get("ref")
        eid = {"person": ctx.person, "thinker": ctx.thinker, "work": ctx.work,
               "cited_work": ctx.cited_work}.get(ent, lambda r: r if isinstance(r, int) else None)(ref)
        if eid:
            db.add(Star(project_id=p.id, entity=ent, entity_id=eid))
    db.flush()
    feats = data.get("features") or {}
    for fname, fn in _hooks("import_project"):
        if fname in feats:
            fn(db, p.id, feats[fname], ctx)
            db.flush()
    report["warnings"] = ctx.warnings
    db.commit()
    return p, report


@router.get("/projects/{pid}/export")
def export_project(pid: int, request: Request, corpus: bool = True, db: Session = Depends(get_db)):
    p = _get(db, pid, request)
    return export_project_data(db, p, corpus=corpus)


class ImportIn(BaseModel):
    data: dict
    name: Optional[str] = None


@router.post("/projects/import")
def import_project(body: ImportIn, db: Session = Depends(get_db)):
    p, report = import_project_data(db, body.data, body.name)
    return {"project": project_out(db, p), "report": report}


@router.post("/projects/{pid}/duplicate")
def duplicate_project(pid: int, request: Request, db: Session = Depends(get_db)):
    src = _get(db, pid, request)
    data = export_project_data(db, src, corpus=False)
    p, report = import_project_data(db, data, name=f"{src.name} (copy)")
    p.starred = False
    db.commit()
    return {"project": project_out(db, p), "report": report}


# ---- saved views and stars

class ViewIn(BaseModel):
    name: str
    route: str
    kind: str = "view"
    state: dict = {}
    starred: bool = False


def view_out(v: SavedView) -> dict:
    return {"id": v.id, "name": v.name, "kind": v.kind, "route": safe_route(v.route), "state": json.loads(v.state or "{}"),
            "starred": v.starred, "created_at": v.created_at.isoformat() if v.created_at else None}


@router.get("/views")
def list_views(p: Project = Depends(current_project), db: Session = Depends(get_db)):
    return [view_out(v) for v in db.scalars(select(SavedView).where(SavedView.project_id == p.id)
                                            .order_by(SavedView.starred.desc(), SavedView.id.desc()))]


def safe_route(route: str) -> str:
    """Saved views are rendered as links for every member: only in-app hash routes, never javascript: or other URLs."""
    return route if isinstance(route, str) and route.startswith("#/") else "#/"


@router.post("/views")
def create_view(body: ViewIn, p: Project = Depends(current_project), db: Session = Depends(get_db)):
    v = SavedView(project_id=p.id, name=body.name.strip()[:200] or "Untitled view", kind=body.kind, route=safe_route(body.route),
                  state=json.dumps(body.state), starred=body.starred)
    db.add(v)
    db.commit()
    return view_out(v)


class ViewPatch(BaseModel):
    name: Optional[str] = None
    starred: Optional[bool] = None
    state: Optional[dict] = None


@router.patch("/views/{vid}")
def patch_view(vid: int, body: ViewPatch, p: Project = Depends(current_project), db: Session = Depends(get_db)):
    v = db.get(SavedView, vid)
    if not v or v.project_id != p.id:
        raise HTTPException(404, "view not found")
    if body.name is not None:
        v.name = body.name.strip()[:200] or v.name
    if body.starred is not None:
        v.starred = body.starred
    if body.state is not None:
        v.state = json.dumps(body.state)
    db.commit()
    return view_out(v)


@router.delete("/views/{vid}")
def delete_view(vid: int, p: Project = Depends(current_project), db: Session = Depends(get_db)):
    v = db.get(SavedView, vid)
    if not v or v.project_id != p.id:
        raise HTTPException(404, "view not found")
    db.delete(v)
    db.commit()
    return {"deleted": vid}


STAR_ENTITIES = {"person", "thinker", "work", "cited_work", "school", "hypothesis", "memo", "paper"}


@router.get("/stars")
def list_stars(entity: Optional[str] = None, p: Project = Depends(current_project), db: Session = Depends(get_db)):
    q = select(Star).where(Star.project_id == p.id)
    if entity:
        q = q.where(Star.entity == entity)
    return [{"entity": s.entity, "entity_id": s.entity_id} for s in db.scalars(q)]


@router.put("/stars/{entity}/{eid}")
def star(entity: str, eid: int, p: Project = Depends(current_project), db: Session = Depends(get_db)):
    if entity not in STAR_ENTITIES:
        raise HTTPException(400, f"can't star a {entity}")
    if not db.scalar(select(Star).where(Star.project_id == p.id, Star.entity == entity, Star.entity_id == eid)):
        db.add(Star(project_id=p.id, entity=entity, entity_id=eid))
        db.commit()
    return {"starred": True}


@router.delete("/stars/{entity}/{eid}")
def unstar(entity: str, eid: int, p: Project = Depends(current_project), db: Session = Depends(get_db)):
    db.execute(delete(Star).where(Star.project_id == p.id, Star.entity == entity, Star.entity_id == eid))
    db.commit()
    return {"starred": False}


def static_paths(db: Session, project_id: int) -> list[str]:
    return ["/projects", "/projects/current", f"/projects/{project_id}", "/views", "/stars"]


# convenience for other features
def project_query(request: Request, db: Session) -> Project:  # non-dependency form
    return current_project(request, db)


__all__ = ["Project", "ProjectThinker", "SavedView", "Star", "current_project", "thinker_ids", "require_thinker",
           "add_thinkers", "get_setting", "set_access_checker", "ensure_default_project", "Query"]
