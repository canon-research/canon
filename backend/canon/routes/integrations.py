"""Integrations: status and settings, federated discovery, linking local records to outside ids, harvesting OA texts."""
from __future__ import annotations

import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..deps import get_db
from ..integrations import IntegrationError, Offline, config, registry, service
from ..integrations.base import ExtWork, norm_doi, setting_view
from ..integrations import http as ihttp
from ..models import CitedWork, ExternalId, Person, Work

router = APIRouter(prefix="/api", tags=["integrations"])

ENTITIES = {"person": Person, "cited_work": CitedWork, "work": Work}


def _err(e: IntegrationError):
    raise HTTPException(503 if isinstance(e, Offline) else 502, str(e))


def known_setting_keys() -> set[str]:
    keys = {s.key for s in config.GLOBAL_SETTINGS}
    for src in registry().values():
        keys |= {s.key for s in src.settings}
        keys.add(f"CANON_{src.name.upper()}_ENABLED")
    return keys


# ---------------------------------------------------------------- status & settings

@router.get("/integrations")
def integrations():
    return {"offline": config.offline(), "contact_email_set": bool(config.contact_email()),
            "settings": [setting_view(s) for s in config.GLOBAL_SETTINGS],
            "sources": [s.describe() for s in registry().values()]}


class SettingsIn(BaseModel):
    values: dict[str, Optional[str]]


@router.put("/integrations/settings")
def save_settings(body: SettingsIn):
    known = known_setting_keys()
    bad = [k for k in body.values if k not in known]
    if bad:
        raise HTTPException(400, f"unknown settings: {', '.join(sorted(bad))}")
    config.save(body.values)
    return integrations()


@router.delete("/integrations/cache")
def clear_cache(source: Optional[str] = None):
    return {"deleted": ihttp.clear_cache(source)}


@router.post("/integrations/{name}/test")
def test_source(name: str):
    src = registry().get(name)
    if not src:
        raise HTTPException(404, "unknown integration")
    if not src.usable():
        return {"ok": False, "status": src.status()}
    try:
        if hasattr(src, "check"):
            detail = src.check()
        elif "search" in src.capabilities:
            detail = f"{len(src.search('citation analysis', 1))} result(s) for a test search"
        elif "doi" in src.capabilities:
            detail = "found" if src.by_doi("10.1038/nature12373") else "test DOI not found"
        else:
            detail = "ready"
        return {"ok": True, "status": src.status(), "detail": detail}
    except IntegrationError as e:
        return {"ok": False, "status": src.status(), "detail": str(e)}


# ---------------------------------------------------------------- discovery

def _sources(s: Optional[str]) -> Optional[list[str]]:
    return [x.strip() for x in s.split(",") if x.strip()] if s else None


@router.get("/discover/search")
def discover_search(q: str, sources: Optional[str] = None, limit: int = Query(10, ge=1, le=50)):
    if not q.strip():
        raise HTTPException(400, "q is required")
    return service.search(q, _sources(sources), limit)


@router.get("/discover/authors")
def discover_authors(q: str, sources: Optional[str] = None, limit: int = Query(10, ge=1, le=50)):
    return service.search_authors(q, _sources(sources), limit)


@router.get("/discover/doi/{doi:path}")
def discover_doi(doi: str):
    d = norm_doi(doi)
    if not d:
        raise HTTPException(400, "not a DOI")
    return service.lookup_doi(d)


@router.get("/discover/{source}/works/{work_id:path}/{direction}")
def discover_graph(source: str, work_id: str, direction: str, limit: int = Query(50, ge=1, le=200)):
    if direction not in ("citations", "references"):
        raise HTTPException(404, "direction must be citations or references")
    try:
        return service.graph(source, work_id, direction, limit)
    except IntegrationError as e:
        _err(e)


class OAIn(BaseModel):
    doi: Optional[str] = None
    title: Optional[str] = None
    authors: list[str] = []
    year: Optional[int] = None
    ids: dict[str, str] = {}


@router.post("/discover/oa")
def discover_oa(body: OAIn):
    if not (body.doi or body.title):
        raise HTTPException(400, "give a doi or a title")
    w = ExtWork(title=body.title or "", source="query", doi=body.doi, authors=body.authors, year=body.year,
                ids=dict(body.ids))
    r = service.find_oa(w)
    return {"links": [l.to_dict() for l in r["links"]], "errors": r["errors"]}


# ---------------------------------------------------------------- linking local records

def _entity_or_404(db: Session, entity: str, eid: int):
    model = ENTITIES.get(entity)
    if not model:
        raise HTTPException(404, "entity must be person, cited_work or work")
    row = db.get(model, eid)
    if not row:
        raise HTTPException(404, f"{entity} not found")
    return row


def _links(db: Session, entity: str, eid: int) -> list[dict]:
    return [{"source": x.source, "value": x.value, "url": x.url, "data": json.loads(x.data) if x.data else None}
            for x in db.scalars(select(ExternalId).where(ExternalId.entity == entity, ExternalId.entity_id == eid))]


@router.get("/links/{entity}/{eid}")
def get_links(entity: str, eid: int, db: Session = Depends(get_db)):
    _entity_or_404(db, entity, eid)
    return _links(db, entity, eid)


class LinkIn(BaseModel):
    source: str
    value: str
    url: Optional[str] = None
    data: Optional[dict] = None


@router.put("/links/{entity}/{eid}")
def put_link(entity: str, eid: int, body: LinkIn, db: Session = Depends(get_db)):
    _entity_or_404(db, entity, eid)
    row = db.scalar(select(ExternalId).where(ExternalId.entity == entity, ExternalId.entity_id == eid,
                                             ExternalId.source == body.source))
    if row is None:
        row = ExternalId(entity=entity, entity_id=eid, source=body.source)
        db.add(row)
    row.value, row.url = body.value[:300], body.url
    row.data = json.dumps(body.data)[:200_000] if body.data is not None else None
    db.commit()
    return _links(db, entity, eid)


@router.delete("/links/{entity}/{eid}/{source}")
def delete_link(entity: str, eid: int, source: str, db: Session = Depends(get_db)):
    row = db.scalar(select(ExternalId).where(ExternalId.entity == entity, ExternalId.entity_id == eid,
                                             ExternalId.source == source))
    if row:
        db.delete(row)
        db.commit()
    return {"ok": True}


@router.get("/cited-works/{cid}/candidates")
def cited_work_candidates(cid: int, sources: Optional[str] = None, limit: int = Query(5, ge=1, le=20),
                          db: Session = Depends(get_db)):
    """Outside records that may be this cited work, best first. Link one with PUT /api/links/cited_work/{id}."""
    cw = db.get(CitedWork, cid)
    if not cw:
        raise HTTPException(404, "cited work not found")
    person = db.get(Person, cw.person_id)
    if not cw.title:
        raise HTTPException(400, "this cited work has no title yet, so it can't be matched")
    q = f"{cw.title} {person.surname if person else ''}".strip()
    r = service.search(q, _sources(sources), limit)
    r["results"] = rank_candidates(r["results"], cw.title, person.surname if person else "", cw.year)
    return r


def rank_candidates(results: list[dict], title: str, surname: str, year: Optional[int]) -> list[dict]:
    from ..names import fold

    t = set(fold(title).split())

    def score(w: dict) -> float:
        wt = set(fold(w.get("title") or "").split())
        s = len(t & wt) / max(1, len(t | wt))
        if surname and any(fold(surname) in fold(a) for a in w.get("authors") or []):
            s += 0.3
        if year and w.get("year"):
            s += 0.2 if abs(w["year"] - year) == 0 else (0.1 if abs(w["year"] - year) <= 2 else -0.1)
        return round(s, 3)

    for w in results:
        w["match_score"] = score(w)
    return sorted(results, key=lambda w: -w["match_score"])


@router.get("/persons/{pid}/candidates")
def person_candidates(pid: int, sources: Optional[str] = None, limit: int = Query(5, ge=1, le=20),
                      db: Session = Depends(get_db)):
    p = db.get(Person, pid)
    if not p:
        raise HTTPException(404, "person not found")
    q = f"{p.given} {p.surname}".strip()
    return service.search_authors(q, _sources(sources), limit)


# ---------------------------------------------------------------- harvesting open-access texts into the corpus

class HarvestIn(BaseModel):
    thinker: str  # "Surname, Given": the bundle the text goes into
    url: Optional[str] = None  # a direct PDF/text URL; if absent, found from doi
    doi: Optional[str] = None
    title: Optional[str] = None
    year: Optional[int] = None
    kind: Optional[str] = None


@router.post("/harvest")
def harvest(body: HarvestIn, db: Session = Depends(get_db)):
    """Download an open-access copy and add it to a thinker's bundle (then it is searched and extracted like any text)."""
    from ..harvest import harvest_into

    try:
        return harvest_into(db, body.thinker, url=body.url, doi=body.doi, title=body.title, year=body.year,
                            kind=body.kind)
    except IntegrationError as e:
        _err(e)
    except ValueError as e:
        raise HTTPException(400, str(e))
