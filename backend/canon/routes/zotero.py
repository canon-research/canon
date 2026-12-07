"""Zotero: list collections, import PDFs into a bundle, export cited works. See docs/integrations/zotero-and-mcp.md."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import zotero
from ..deps import get_db
from ..integrations import IntegrationError, NotConfigured, Offline

router = APIRouter(prefix="/api/zotero", tags=["zotero"])


def _err(e: IntegrationError):
    raise HTTPException(400 if isinstance(e, NotConfigured) else 503 if isinstance(e, Offline) else 502, str(e))


@router.get("/collections")
def collections():
    try:
        return zotero.list_collections()
    except IntegrationError as e:
        _err(e)


class ImportIn(BaseModel):
    thinker: str  # "Surname, Given": the bundle the PDFs go into
    collection_key: Optional[str] = None  # default: the whole library's top-level items
    limit: Optional[int] = None  # most new works to import
    start: int = 0


@router.post("/import")
def import_items(body: ImportIn, db: Session = Depends(get_db)):
    try:
        return zotero.import_items(db, body.thinker, body.collection_key, body.limit, body.start)
    except IntegrationError as e:
        _err(e)
    except ValueError as e:
        raise HTTPException(400, str(e))


class ExportIn(BaseModel):
    thinker_id: int
    collection_name: str
    person_id: Optional[int] = None


@router.post("/export")
def export_cited(body: ExportIn, db: Session = Depends(get_db)):
    try:
        return zotero.export_cited(db, body.thinker_id, body.collection_name, body.person_id)
    except LookupError as e:
        raise HTTPException(404, str(e))
    except IntegrationError as e:
        _err(e)
    except ValueError as e:
        raise HTTPException(400, str(e))
