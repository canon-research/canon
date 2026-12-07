"""Re-read a claim (DESIGN.md §3.8): check what someone else says an author wrote against the held text.

Paste a passage and its footnote (or upload a screenshot): Canon parses the footnote, finds the cited work and page in
the library, compares the quotation word by word and weighs the claim against the source.
"""
from __future__ import annotations

import json
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...deps import get_db
from ...models import TextChunk, Work
from ...portable import ImportCtx, Refs
from ..projects import Project, current_project
from . import logic, vision
from .models import ClaimCheck

ORDER = 100
router = APIRouter(prefix="/api/claims", tags=["claims"])


def out(db: Session, c: ClaimCheck) -> dict:
    w = db.get(Work, c.work_id) if c.work_id else None
    return {"id": c.id, "input_text": c.input_text, "footnote": c.footnote, "source": c.source,
            "parsed": json.loads(c.parsed or "{}"), "resolution": json.loads(c.resolution or "{}"),
            "work": {"id": w.id, "title": w.title, "year": w.year, "thinker": w.thinker.name} if w else None,
            "page": c.page, "printed_page": c.printed_page, "quote": c.quote, "quote_status": c.quote_status,
            "similarity": c.similarity, "diff": json.loads(c.diff or "[]"), "source_excerpt": c.source_excerpt,
            "verdict": c.verdict, "explanation": c.explanation,
            "ai": {"method": c.method, "provider": c.model.split(":")[0] if c.model else "none",
                   "model": c.model.split(":", 1)[1] if ":" in c.model else None, "cost_usd": c.cost_usd, "note": ""},
            "created_at": c.created_at.isoformat() if c.created_at else None}


class CheckIn(BaseModel):
    text: str
    footnote: str = ""
    source: str = "text"
    use_llm: bool = True


@router.post("/check")
def check(body: CheckIn, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    text = body.text.strip()
    if not text and not body.footnote.strip():
        raise HTTPException(400, "paste the passage (and its footnote) to check")
    r = logic.check_claim(db, project.id, text, body.footnote.strip(), use_llm=body.use_llm)
    ch, w, ai = r["chunk"], r["work"], r["ai"]
    c = ClaimCheck(project_id=project.id, input_text=text, footnote=body.footnote.strip(),
                   source="image" if body.source == "image" else "text", parsed=json.dumps(r["parsed"]),
                   work_id=w.id if w else None, page=ch.page if ch else None, printed_page=ch.printed_page if ch else None,
                   resolution=json.dumps(r["resolution"]), quote=r["quote"], quote_status=r["quote_status"],
                   similarity=r["similarity"], diff=json.dumps(r["diff"]), source_excerpt=r["excerpt"],
                   verdict=r["verdict"], explanation=r["explanation"], method=ai.method,
                   model=f"{ai.provider}:{ai.model}" if ai.method == "llm" else "", cost_usd=ai.cost_usd)
    db.add(c)
    db.commit()
    return out(db, c)


@router.post("/transcribe")
async def transcribe(image: UploadFile = File(...), project: Project = Depends(current_project), db: Session = Depends(get_db)):
    """Read a screenshot into passage and footnote text (needs Claude or an Ollama vision model)."""
    data = await image.read()
    if len(data) > 8_000_000:
        raise HTTPException(400, "the image is over 8 MB; crop it to the passage")
    media = image.content_type or ""
    if media == "image/jpg":
        media = "image/jpeg"
    r = vision.transcribe(db, data, media)
    db.commit()
    return r


@router.get("/capabilities")
def capabilities():
    return {"images": vision.can_read_images()}


@router.get("")
def history(project: Project = Depends(current_project), db: Session = Depends(get_db)):
    return [out(db, c) for c in db.scalars(select(ClaimCheck).where(ClaimCheck.project_id == project.id)
                                           .order_by(ClaimCheck.id.desc()).limit(200))]


def _mine(db: Session, project: Project, cid: int) -> ClaimCheck:
    c = db.get(ClaimCheck, cid)
    if not c or c.project_id != project.id:
        raise HTTPException(404, "claim check not found")
    return c


@router.get("/{cid}")
def get_check(cid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    return out(db, _mine(db, project, cid))


@router.delete("/{cid}")
def delete_check(cid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    db.delete(_mine(db, project, cid))
    db.commit()
    return {"deleted": cid}


# ---------------------------------------------------------------- hooks

def export_project(db: Session, project_id: int) -> dict:
    refs = Refs(db)
    rows = []
    for c in db.scalars(select(ClaimCheck).where(ClaimCheck.project_id == project_id).order_by(ClaimCheck.id)):
        sha, page = refs.work(c.work_id), c.page
        rows.append({"input_text": c.input_text, "footnote": c.footnote, "source": c.source, "parsed": json.loads(c.parsed or "{}"),
                     "work": sha, "page": page, "printed_page": c.printed_page, "resolution": json.loads(c.resolution or "{}"),
                     "quote": c.quote, "quote_status": c.quote_status, "similarity": c.similarity,
                     "diff": json.loads(c.diff or "[]"), "source_excerpt": c.source_excerpt, "verdict": c.verdict,
                     "explanation": c.explanation, "method": c.method, "model": c.model, "cost_usd": c.cost_usd})
    return {"checks": rows}


def import_project(db: Session, project_id: int, data: dict, ctx: ImportCtx) -> None:
    for d in data.get("checks") or []:
        db.add(ClaimCheck(project_id=project_id, input_text=d["input_text"], footnote=d.get("footnote", ""),
                          source=d.get("source", "text"), parsed=json.dumps(d.get("parsed") or {}), work_id=ctx.work(d.get("work")),
                          page=d.get("page"), printed_page=d.get("printed_page"), resolution=json.dumps(d.get("resolution") or {}),
                          quote=d.get("quote", ""), quote_status=d.get("quote_status", "none"), similarity=d.get("similarity"),
                          diff=json.dumps(d.get("diff") or []), source_excerpt=d.get("source_excerpt", ""),
                          verdict=d.get("verdict", "unchecked"), explanation=d.get("explanation", ""),
                          method=d.get("method", "heuristic"), model=d.get("model", ""), cost_usd=d.get("cost_usd", 0.0)))
    db.flush()


def seed_demo(db: Session, project_id: int) -> None:
    """Two checks on the sample corpus: a faithful quotation of Thornfield, and a doctored one."""
    from sqlalchemy import func

    if db.scalar(select(func.count()).select_from(ClaimCheck).where(ClaimCheck.project_id == project_id)):
        return
    ch = db.scalar(select(TextChunk).join(Work, Work.id == TextChunk.work_id)
                   .where(Work.title.like("Agrarian Origins%"), TextChunk.printed_page == "43"))
    if not ch:
        return
    quote = "the commodification of land, labour and money was not a spontaneous outgrowth of trade but a deliberate " \
            "political project"
    fn = 'Ada Thornfield, "Agrarian Origins of the Market Economy: Enclosure, Rent, and the Transition Debate," *Agrarian Review* 3, no. 2 (1978): 43.'
    cases = [
        (f"In her account of the transition, Thornfield holds that “{quote}”, and so the land market must be read as "
         f"a political creation.[^1]", fn),
        ("Thornfield insists that “the commodification of land was a spontaneous outgrowth of trade that required no "
         "political project at all”, a view she repeats throughout.[^1]", fn),
    ]
    for text, foot in cases:
        r = logic.check_claim(db, project_id, text, foot, use_llm=False)
        w, chunk, a = r["work"], r["chunk"], r["ai"]
        db.add(ClaimCheck(project_id=project_id, input_text=text, footnote=foot, parsed=json.dumps(r["parsed"]),
                          work_id=w.id if w else None, page=chunk.page if chunk else None,
                          printed_page=chunk.printed_page if chunk else None, resolution=json.dumps(r["resolution"]),
                          quote=r["quote"], quote_status=r["quote_status"], similarity=r["similarity"],
                          diff=json.dumps(r["diff"]), source_excerpt=r["excerpt"], verdict=r["verdict"],
                          explanation=r["explanation"], method=a.method))
    db.flush()


def static_paths(db: Session, project_id: int) -> list[str]:
    ids = list(db.scalars(select(ClaimCheck.id).where(ClaimCheck.project_id == project_id)))
    return ["/claims", "/claims/capabilities"] + [f"/claims/{i}" for i in ids]
