"""Bibliography exports and the citation-ledger CSV. See docs/integrations/zotero-and-mcp.md."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from .. import exports
from ..deps import get_db
from ..models import Person, Thinker

router = APIRouter(prefix="/api", tags=["exports"])


def _thinker(db: Session, tid: int) -> Thinker:
    t = db.get(Thinker, tid)
    if not t:
        raise HTTPException(404, "thinker not found")
    return t


def _check_person(db: Session, person_id: Optional[int]):
    if person_id and not db.get(Person, person_id):
        raise HTTPException(404, "person not found")


@router.get("/thinkers/{tid}/export")
def export_bibliography(tid: int, format: str = Query("bibtex"), scope: str = Query("held"),
                        person_id: Optional[int] = None, db: Session = Depends(get_db)):
    """BibTeX, RIS or CSL-JSON of a thinker's held works or of the works they cite."""
    if format not in exports.FORMATS:
        raise HTTPException(400, f"format must be one of {', '.join(exports.FORMATS)}")
    if scope not in exports.SCOPES:
        raise HTTPException(400, f"scope must be one of {', '.join(exports.SCOPES)}")
    t = _thinker(db, tid)
    _check_person(db, person_id)
    ctype, ext = exports.FORMATS[format]
    body = exports.export_text(db, t, format, scope, person_id)
    name = exports.filename(t, scope, ext)
    return Response(body, media_type=f"{ctype}; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/thinkers/{tid}/ledger.csv")
def ledger_csv(tid: int, person_id: Optional[int] = None, db: Session = Depends(get_db)):
    """Citation events of a thinker (one cited person or all) as CSV."""
    t = _thinker(db, tid)
    _check_person(db, person_id)
    name = exports.filename(t, "ledger" + (f"-{person_id}" if person_id else ""), "csv")
    return Response(exports.ledger_csv(db, t, person_id), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})
