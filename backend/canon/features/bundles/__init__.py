"""Reading bundles (DESIGN.md §3.8, "Bundle rail"): named reading lists, including bundles built around one footnote.

A footnote bundle holds the citing text, the works the note cites, held texts by other thinkers that cite the same
works, texts that criticise them, and held texts from before and after. "Assemble" groups the items into a numbered
outline; acquisition tracking, a read counter, stale detection and exports (Markdown, BibTeX, a ZIP of the texts)
come with it.
"""
from __future__ import annotations

import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...deps import get_db
from ...models import CitationEvent, CitedWork, Thinker, Work
from ...portable import ImportCtx, Refs
from ..projects import Project, current_project, thinker_ids
from . import logic as lg
from .models import Bundle, BundleItem

ORDER = 100
router = APIRouter(prefix="/api/bundles", tags=["bundles"])


def item_out(db: Session, i: BundleItem) -> dict:
    return {"id": i.id, "kind": i.kind, "ref_id": i.ref_id, "title": i.title, "year": i.year, "authors": i.authors,
            "role": i.role, "must": i.must, "acquisition": i.acquisition, "read": i.read, "manual": i.manual,
            "section_index": i.section_index, "order": i.order, "note": i.note}


def bundle_out(db: Session, b: Bundle, detail: bool = False) -> dict:
    lg.refresh_status(db, b)
    c = lg.counts(db, b)
    out = {"id": b.id, "name": b.name, "description": b.description, "origin": b.origin, "origin_ref": b.origin_ref,
           "origin_query": b.origin_query, "status": b.status, "assembled_at": b.assembled_at.isoformat() if b.assembled_at else None,
           "counts": c, "counts_line": lg.counts_line(c), "readings_line": f"Readings · {c['read']} of {c['items']} read",
           "export_path": f"/api/bundles/{b.id}/export?format=zip"}
    if detail:
        sections = {s["index"]: s["title"] for s in lg.jl(b.outline, [])}
        out["outline"] = lg.jl(b.outline, [])
        out["items"] = [item_out(db, i) for i in lg.ordered_items(db, b)]
        out["sections"] = [{"index": n, "title": t, "items": [item_out(db, i) for i in lg.ordered_items(db, b) if i.section_index == n]}
                           for n, t in sections.items()]
        out["unplaced"] = [item_out(db, i) for i in lg.ordered_items(db, b) if not i.section_index]
        if b.origin == "footnote" and b.origin_ref:
            e = db.get(CitationEvent, b.origin_ref)
            out["footnote"] = {"event_id": e.id, "work_id": e.work_id, "page": e.page, "marker": e.marker,
                               "note_text": e.note_text} if e else None
    return out


def _mine(db: Session, project: Project, bid: int) -> Bundle:
    b = db.get(Bundle, bid)
    if not b or b.project_id != project.id:
        raise HTTPException(404, "bundle not found")
    return b


class BundleIn(BaseModel):
    name: str
    description: str = ""


class FootnoteIn(BaseModel):
    event_id: int
    name: str = ""


class SearchIn(BaseModel):
    q: str
    name: str = ""


class CohortIn(BaseModel):
    cohort_id: int


class ItemIn(BaseModel):
    kind: str = "held_work"  # held_work | external
    work_id: Optional[int] = None
    title: str = ""
    year: Optional[int] = None
    authors: str = ""
    must: bool = False


class ItemPatch(BaseModel):
    must: Optional[bool] = None
    read: Optional[bool] = None
    acquisition: Optional[str] = None
    note: Optional[str] = None
    section_index: Optional[int] = None


class BundlePatch(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None


@router.get("")
def list_bundles(project: Project = Depends(current_project), db: Session = Depends(get_db)):
    return [bundle_out(db, b) for b in db.scalars(select(Bundle).where(Bundle.project_id == project.id).order_by(Bundle.id.desc()))]


@router.post("")
def create_bundle(body: BundleIn, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    if not body.name.strip():
        raise HTTPException(400, "give the bundle a name")
    b = Bundle(project_id=project.id, name=body.name.strip()[:300], description=body.description, origin="manual")
    db.add(b)
    db.commit()
    return bundle_out(db, b, True)


@router.post("/from-footnote")
def from_footnote(body: FootnoteIn, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    e = db.get(CitationEvent, body.event_id)
    w = db.get(Work, e.work_id) if e else None
    if not e or not w or w.thinker_id not in thinker_ids(db, project.id):
        raise HTTPException(404, "citation not found in this project")
    if e.location not in ("footnote", "endnote"):
        raise HTTPException(400, "pick a footnote or endnote citation")
    b = Bundle(project_id=project.id, name=body.name.strip()[:300], origin="footnote", origin_ref=e.id)
    db.add(b)
    db.flush()
    lg.populate_footnote(db, b, project.id)
    lg.assemble(db, b)
    db.commit()
    return bundle_out(db, b, True)


@router.post("/from-search")
def from_search(body: SearchIn, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    if not body.q.strip():
        raise HTTPException(400, "give a search")
    b = Bundle(project_id=project.id, name=(body.name.strip() or f"Search: {body.q.strip()}")[:300], origin="search",
               origin_query=body.q.strip())
    db.add(b)
    db.flush()
    lg.populate_search(db, b, project.id, b.origin_query)
    if not db.scalar(select(BundleItem.id).where(BundleItem.bundle_id == b.id).limit(1)):
        db.rollback()
        raise HTTPException(400, "that search finds nothing in the held texts")
    lg.assemble(db, b)
    db.commit()
    return bundle_out(db, b, True)


@router.post("/from-cohort")
def from_cohort(body: CohortIn, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    """The works an engaged cohort member is cited for: held ones to read, cited ones still to find."""
    from ..cohorts.models import Cohort, CohortMember

    c = db.get(Cohort, body.cohort_id)
    if not c or c.project_id != project.id:
        raise HTTPException(404, "cohort not found")
    b = Bundle(project_id=project.id, name=f"Cohort: {c.phrase}"[:300], origin="cohort", origin_query=c.phrase)
    db.add(b)
    db.flush()
    for m in db.scalars(select(CohortMember).where(CohortMember.cohort_id == c.id, CohortMember.decision == "keep",
                                                   CohortMember.engaged.is_(True), CohortMember.person_id.is_not(None))):
        for cw in db.scalars(select(CitedWork).join(CitationEvent, CitationEvent.cited_work_id == CitedWork.id)
                             .join(Work, Work.id == CitationEvent.work_id)
                             .where(CitedWork.person_id == m.person_id, Work.thinker_id == c.thinker_id).distinct()):
            w = lg.held_match(db, project.id, cw)
            lg.add_item(db, b, "held_work", w.id, role="other", must=m.circle == "founder") if w else \
                lg.add_item(db, b, "cited_work", cw.id, role="other", must=m.circle == "founder")
    lg.assemble(db, b)
    db.commit()
    return bundle_out(db, b, True)


@router.get("/footnotes")
def footnotes(work_id: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    """The notes of one held text that cite something: the picker for 'new bundle from a footnote'."""
    w = db.get(Work, work_id)
    if not w or w.thinker_id not in thinker_ids(db, project.id):
        raise HTTPException(404, "text not found in this project")
    seen: dict[tuple, dict] = {}
    for e in db.scalars(select(CitationEvent).where(CitationEvent.work_id == w.id, CitationEvent.location.in_(("footnote", "endnote")),
                                                    CitationEvent.status != "rejected").order_by(CitationEvent.page, CitationEvent.id)):
        k = (e.page, e.marker or f"e{e.id}")
        if k not in seen:
            seen[k] = {"event_id": e.id, "page": e.page, "marker": e.marker, "note_text": e.note_text or e.raw, "cites": 0}
        seen[k]["cites"] += 1
    return list(seen.values())


@router.get("/work-search")
def work_search(q: str = "", project: Project = Depends(current_project), db: Session = Depends(get_db)):
    """Held works in the project matching a title or author, for adding to a manual bundle."""
    q = q.strip().lower()
    rows = db.execute(select(Work, Thinker).join(Thinker, Thinker.id == Work.thinker_id)
                      .where(Work.thinker_id.in_(thinker_ids(db, project.id))).order_by(Work.year)).all()
    return [{"id": w.id, "title": w.title, "year": w.year, "thinker": t.name} for w, t in rows
            if not q or q in w.title.lower() or q in t.name.lower()][:30]


@router.get("/{bid}")
def get_bundle(bid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    b = _mine(db, project, bid)
    lg.acquisition_sync(db, project.id, b)
    out = bundle_out(db, b, True)
    db.commit()
    return out


@router.patch("/{bid}")
def patch_bundle(bid: int, body: BundlePatch, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    b = _mine(db, project, bid)
    if body.name is not None and body.name.strip():
        b.name = body.name.strip()[:300]
    if body.description is not None:
        b.description = body.description
    db.commit()
    return bundle_out(db, b, True)


@router.delete("/{bid}")
def delete_bundle(bid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    db.delete(_mine(db, project, bid))
    db.commit()
    return {"deleted": bid}


@router.post("/{bid}/items")
def add_item(bid: int, body: ItemIn, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    b = _mine(db, project, bid)
    if body.kind == "held_work":
        w = db.get(Work, body.work_id) if body.work_id else None
        if not w or w.thinker_id not in thinker_ids(db, project.id):
            raise HTTPException(404, "text not found in this project")
        it = lg.add_item(db, b, "held_work", w.id, must=body.must, manual=True)
    elif body.kind == "external":
        if not body.title.strip():
            raise HTTPException(400, "give the citation text")
        it = lg.add_item(db, b, "external", None, title=body.title.strip(), year=body.year, authors=body.authors,
                         must=body.must, manual=True)
    else:
        raise HTTPException(400, "kind must be held_work or external")
    if it is None:
        raise HTTPException(400, "already in this bundle")
    if b.assembled_at:
        lg.refresh_status(db, b)
    db.commit()
    return bundle_out(db, b, True)


@router.patch("/{bid}/items/{iid}")
def patch_item(bid: int, iid: int, body: ItemPatch, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    b = _mine(db, project, bid)
    i = db.get(BundleItem, iid)
    if not i or i.bundle_id != b.id:
        raise HTTPException(404, "item not found")
    if body.acquisition is not None:
        if body.acquisition not in lg.ACQ:
            raise HTTPException(400, f"acquisition must be one of {', '.join(lg.ACQ)}")
        i.acquisition = body.acquisition
    for f in ("must", "read", "note", "section_index"):
        v = getattr(body, f)
        if v is not None:
            setattr(i, f, v)
    db.commit()
    return bundle_out(db, b, True)


@router.delete("/{bid}/items/{iid}")
def delete_item(bid: int, iid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    b = _mine(db, project, bid)
    i = db.get(BundleItem, iid)
    if not i or i.bundle_id != b.id:
        raise HTTPException(404, "item not found")
    db.delete(i)
    db.commit()
    return bundle_out(db, b, True)


@router.post("/{bid}/assemble")
def assemble(bid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    b = _mine(db, project, bid)
    if not db.scalar(select(BundleItem.id).where(BundleItem.bundle_id == b.id).limit(1)):
        raise HTTPException(400, "the bundle is empty; add some texts first")
    r = lg.assemble(db, b)
    db.commit()
    return {**bundle_out(db, b, True), "ai": r.as_dict()}


@router.post("/{bid}/rebuild")
def rebuild(bid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    b = _mine(db, project, bid)
    lg.rebuild(db, b, project.id)
    r = lg.assemble(db, b)
    db.commit()
    return {**bundle_out(db, b, True), "ai": r.as_dict()}


@router.get("/{bid}/export")
def export(bid: int, format: str = Query("markdown"), project: Project = Depends(current_project), db: Session = Depends(get_db)):
    b = _mine(db, project, bid)
    name = lg.slug(b.name)
    if format in ("markdown", "md"):
        return Response(lg.to_markdown(db, b), media_type="text/markdown; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{name}.md"'})
    if format in ("bibtex", "bib"):
        return Response(lg.to_bibtex(db, b), media_type="application/x-bibtex; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{name}.bib"'})
    if format == "zip":
        return Response(lg.to_zip(db, b), media_type="application/zip",
                        headers={"Content-Disposition": f'attachment; filename="{name}.zip"'})
    raise HTTPException(400, "format must be markdown, bibtex or zip")


# ---------------------------------------------------------------- hooks

def export_project(db: Session, project_id: int) -> dict:
    refs = Refs(db)
    out = []
    for b in db.scalars(select(Bundle).where(Bundle.project_id == project_id).order_by(Bundle.id)):
        items = []
        for i in db.scalars(select(BundleItem).where(BundleItem.bundle_id == b.id).order_by(BundleItem.id)):
            ref = refs.work(i.ref_id) if i.kind == "held_work" else refs.cited_work(i.ref_id) if i.kind == "cited_work" else None
            items.append({"kind": i.kind, "ref": ref, "title": i.title, "year": i.year, "authors": i.authors, "role": i.role,
                          "must": i.must, "acquisition": i.acquisition, "read": i.read, "manual": i.manual,
                          "section_index": i.section_index, "order": i.order, "note": i.note})
        out.append({"name": b.name, "description": b.description, "origin": b.origin, "origin_event": refs.event(b.origin_ref),
                    "origin_query": b.origin_query, "outline": lg.jl(b.outline, []), "status": b.status,
                    "assembled_at": b.assembled_at.isoformat() if b.assembled_at else None, "items": items})
    return {"bundles": out}


def import_project(db: Session, project_id: int, data: dict, ctx: ImportCtx) -> None:
    from datetime import datetime

    for d in data.get("bundles") or []:
        b = Bundle(project_id=project_id, name=d["name"], description=d.get("description", ""), origin=d.get("origin", "manual"),
                   origin_ref=ctx.event(d.get("origin_event")), origin_query=d.get("origin_query", ""),
                   outline=json.dumps(d.get("outline") or []), status="stale",
                   assembled_at=datetime.fromisoformat(d["assembled_at"]) if d.get("assembled_at") else None)
        db.add(b)
        db.flush()
        for i in d.get("items") or []:
            ref = ctx.work(i.get("ref")) if i["kind"] == "held_work" else ctx.cited_work(i.get("ref"), i.get("title"), i.get("year")) \
                if i["kind"] == "cited_work" else None
            if i["kind"] != "external" and ref is None:
                ctx.warnings.append(f"Bundle \"{b.name}\": item \"{i.get('title')}\" is not in this install and was skipped.")
                continue
            db.add(BundleItem(bundle_id=b.id, kind=i["kind"], ref_id=ref, title=i.get("title", ""), year=i.get("year"),
                              authors=i.get("authors", ""), role=i.get("role", "other"), must=i.get("must", False),
                              acquisition=i.get("acquisition", "wanted"), read=i.get("read", False), manual=i.get("manual", False),
                              section_index=i.get("section_index", 0), order=i.get("order", 0), note=i.get("note", "")))
        db.flush()
        b.fingerprint = lg.fingerprint(db, b)  # an imported bundle is current for the corpus it now sits in
        b.status = "current" if b.assembled_at else "current"


def seed_demo(db: Session, project_id: int) -> None:
    """One assembled footnote bundle: footnote 1 of Vance's 1984 article, which cites Polanyi."""
    if db.scalar(select(Bundle.id).where(Bundle.project_id == project_id).limit(1)):
        return
    ev = db.scalar(select(CitationEvent).join(Work, Work.id == CitationEvent.work_id)
                   .where(Work.title.like("Markets as Social Institutions%"), CitationEvent.marker == "1",
                          CitationEvent.location == "footnote", CitationEvent.cited_work_id.is_not(None)))
    if not ev:
        return
    b = Bundle(project_id=project_id, name="", origin="footnote", origin_ref=ev.id)
    db.add(b)
    db.flush()
    lg.populate_footnote(db, b, project_id)
    lg.assemble(db, b, use_llm=False)
    first = db.scalar(select(BundleItem).where(BundleItem.bundle_id == b.id, BundleItem.kind == "held_work", BundleItem.must.is_(True)))
    if first:
        first.read = True
    wanted = db.scalar(select(BundleItem).where(BundleItem.bundle_id == b.id, BundleItem.acquisition == "wanted"))
    if wanted:
        wanted.acquisition = "being_fetched"
    db.flush()


def static_paths(db: Session, project_id: int) -> list[str]:
    ids = list(db.scalars(select(Bundle.id).where(Bundle.project_id == project_id)))
    return ["/bundles"] + [f"/bundles/{i}" for i in ids]
