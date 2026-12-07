"""Shared citation universes (DESIGN.md §3.5): compare two or more thinkers' citations, with engagement depth.

Nothing is stored: every answer is computed from the citation events under the universe filters.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...deps import get_db
from ...models import Thinker
from ..engagement.query import filters
from ..projects import Project, current_project, thinker_ids
from . import service

ORDER = 60
DEFAULT_QUERY = "min_events=1&top=60&rank=events&self=false"
SAMPLE_PAIRS = [("Thornfield", "Okafor"), ("Vance", "Reyes")]

router = APIRouter(prefix="/api/compare", tags=["compare"])


@router.get("")
def compare(thinkers: str, f=Depends(filters), project: Project = Depends(current_project), db: Session = Depends(get_db)):
    """thinkers=3,1[,..] (2 to 6 thinker ids, in the order they should appear). Same filters as the universe."""
    out = service.compare(db, project, service.load_thinkers(db, project, thinkers), f)
    db.commit()
    return out


@router.get("/usage")
def usage(thinkers: str, person: int, f=Depends(filters), project: Project = Depends(current_project),
          db: Session = Depends(get_db)):
    """How each compared thinker uses one shared person: their contexts side by side plus a similarity score."""
    return service.usage(db, project, service.load_thinkers(db, project, thinkers), person, f)


def default_pairs(db: Session, project_id: int) -> list[list[int]]:
    """The comparisons the static demo serves: the sample pairs by name, else the first two thinkers."""
    ts = list(db.scalars(select(Thinker).where(Thinker.id.in_(thinker_ids(db, project_id))).order_by(Thinker.id)))
    by = {t.name.split(",")[0]: t.id for t in ts}
    pairs = [[by[a], by[b]] for a, b in SAMPLE_PAIRS if a in by and b in by]
    return pairs or ([[ts[0].id, ts[1].id]] if len(ts) > 1 else [])


def static_paths(db: Session, project_id: int) -> list[str]:
    from ...api import Filters

    from ..projects import Project as P

    project = db.get(P, project_id)
    out = []
    for pair in default_pairs(db, project_id):
        ts = [db.get(Thinker, i) for i in pair]
        q = f"thinkers={','.join(map(str, pair))}"
        out.append(f"/compare?{q}&{DEFAULT_QUERY}")
        data = service.compare(db, project, ts, Filters())
        out += [f"/compare/usage?{q}&person={r['person_id']}&{DEFAULT_QUERY}" for r in data["shared"]]
    return out
