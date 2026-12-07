"""Conceptual search: a query (optionally blended with a thinker's voice), filters, best sentence highlighted."""
from __future__ import annotations

import numpy as np
from sqlalchemy.orm import Session

from ... import embed
from ..projects import Project
from . import index
from .textutil import sentences


def _unit(v: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(v)
    return v / n if n else v


def best_sentence(text: str, qv: np.ndarray) -> dict:
    sents = sentences(text)
    if len(sents) <= 1:
        return {"start": 0, "end": len(text), "sentence": text}
    vecs = embed.embed_texts([s for _, _, s in sents])
    if vecs.shape[1] != qv.shape[0]:
        return {"start": sents[0][0], "end": sents[0][1], "sentence": sents[0][2]}
    j = int(np.argmax(vecs @ qv))
    s, e, t = sents[j]
    return {"start": s, "end": e, "sentence": t}


def result_row(r: dict, score: float, qv: np.ndarray, **extra) -> dict:
    hl = best_sentence(r["text"], qv)
    return {"passage_id": r["id"], "work_id": r["work_id"], "work": r["work"], "year": r["year"], "kind": r["kind"],
            "thinker_id": r["thinker_id"], "thinker": r["thinker"], "page": r["page"], "printed_page": r["printed_page"],
            "text": r["text"], "highlight": hl, "score": round(float(score), 4), **extra}


def passes(r: dict, thinkers, year_from, year_to, kinds) -> bool:
    if thinkers and r["thinker_id"] not in thinkers:
        return False
    if year_from is not None and not (r["year"] is not None and r["year"] >= year_from):
        return False
    if year_to is not None and not (r["year"] is not None and r["year"] <= year_to):
        return False
    return not kinds or r["kind"] in kinds


def search(db: Session, project: Project, q: str, *, anchor: int | None = None, weight: float = 0.35,
           thinkers: list[int] | None = None, year_from: int | None = None, year_to: int | None = None,
           kinds: list[str] | None = None, limit: int = 20, exclude_anchor: bool = True) -> dict:
    lazily = index.ensure_indexed(db, project)
    units = index.load_units(db, project)
    qv = _unit(embed.query_vec(q)) if q.strip() else None
    anchor_name = None
    if anchor is not None:
        voices = index.voice_vectors(db, project)
        av = voices.get(anchor)
        if av is not None and (qv is None or av.shape == qv.shape):
            qv = _unit(av) if qv is None else _unit((1 - weight) * qv + weight * av)
            anchor_name = next((r["thinker"] for r in units.rows if r["thinker_id"] == anchor), None)
    out = {"query": q, "anchor": {"thinker_id": anchor, "name": anchor_name, "weight": weight} if anchor_name else None,
           "model": embed.info(), "indexed_now": lazily, "candidates": 0, "results": []}
    if qv is None or not len(units.rows) or units.matrix.shape[1] != qv.shape[0]:
        return out
    ok = [i for i, r in enumerate(units.rows) if passes(r, thinkers, year_from, year_to, kinds)
          and not (anchor_name and exclude_anchor and r["thinker_id"] == anchor)]
    out["candidates"] = len(ok)
    if not ok:
        return out
    sims = units.matrix[ok] @ qv
    order = np.argsort(-sims)[:limit]
    out["results"] = [result_row(units.rows[ok[j]], sims[j], qv) for j in order]
    return out


def similar(db: Session, project: Project, passage_id: int, *, limit: int = 8, other_thinkers: bool = False,
            thinkers: list[int] | None = None) -> dict | None:
    index.ensure_indexed(db, project)
    units = index.load_units(db, project)
    pos = units.index_of().get(passage_id)
    if pos is None:
        return None
    me = units.rows[pos]
    qv = units.matrix[pos]
    sims = units.matrix @ qv
    order = [j for j in np.argsort(-sims) if j != pos and (not thinkers or units.rows[j]["thinker_id"] in thinkers)
             and not (other_thinkers and units.rows[j]["thinker_id"] == me["thinker_id"])][:limit]
    return {"passage": result_row(me, 1.0, qv), "model": embed.info(),
            "results": [result_row(units.rows[j], sims[j], qv) for j in order]}
