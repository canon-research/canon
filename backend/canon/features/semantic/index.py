"""Building and reading the index: passages, and vectors for chunks, passages, works and thinker voices."""
from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass

import numpy as np
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ... import demo, embed
from ...embed import Embedding
from ...models import TextChunk, Thinker, Work
from ..projects import Project, thinker_ids
from .models import Passage, SemanticCache
from .textutil import paragraphs

MIN_PASSAGE_CHARS = 60
BATCH = 64


def _digest(text: str) -> str:
    return hashlib.blake2b((text or "").encode(), digest_size=8).hexdigest()


def _chunks(db: Session, project: Project, thinkers: list[int] | None = None):
    tids = thinker_ids(db, project.id)
    if thinkers is not None:
        tids = [t for t in tids if t in thinkers]
    if not tids:
        return []
    q = (select(TextChunk).join(Work, Work.id == TextChunk.work_id).where(Work.thinker_id.in_(tids))
         .order_by(Work.id, TextChunk.page))
    return list(db.scalars(q))


def split_passages(db: Session, chunks: list[TextChunk]) -> int:
    """Create or refresh Passage rows for the chunks. Returns how many chunks were (re)split."""
    have: dict[int, list[Passage]] = {}
    ids = [c.id for c in chunks]
    for i in range(0, len(ids), 500):
        for p in db.scalars(select(Passage).where(Passage.chunk_id.in_(ids[i:i + 500]))):
            have.setdefault(p.chunk_id, []).append(p)
    n = 0
    for c in chunks:
        dig = _digest(c.text)
        cur = have.get(c.id, [])
        if cur and all(p.chunk_digest == dig for p in cur):
            continue
        if cur:
            embed.forget(db, "passage", [p.id for p in cur])
            db.execute(delete(Passage).where(Passage.chunk_id == c.id))
            db.flush()
        k = 0
        for s, e, t in paragraphs(c.text):
            if len(t) < MIN_PASSAGE_CHARS:
                continue
            db.add(Passage(chunk_id=c.id, work_id=c.work_id, idx=k, text=t, start=s, end=e, chunk_digest=dig))
            k += 1
        n += 1
    db.flush()
    return n


@dataclass
class Units:
    """Passages of a project with the metadata search needs, and their unit vectors (rows align with `rows`)."""
    rows: list[dict]
    matrix: np.ndarray

    def index_of(self) -> dict[int, int]:
        return {r["id"]: i for i, r in enumerate(self.rows)}


def signature(db: Session, project: Project) -> str:
    tids = thinker_ids(db, project.id)
    if not tids:
        return "empty"
    n, mx = db.execute(select(func.count(Passage.id), func.max(Passage.id)).join(Work, Work.id == Passage.work_id)
                       .where(Work.thinker_id.in_(tids))).one()
    return f"{embed.embedder().name}:{len(tids)}:{n}:{mx}"


def status(db: Session, project: Project) -> dict:
    tids = thinker_ids(db, project.id)
    model = embed.embedder().name
    out = {"model": model, "info": embed.info(), "kinds": {}}
    if not tids:
        out["kinds"] = {k: {"total": 0, "indexed": 0} for k in ("chunk", "passage", "work", "thinker")}
        out.update(ready=True, missing=0)
        return out
    chunk_ids = list(db.scalars(select(TextChunk.id).join(Work, Work.id == TextChunk.work_id).where(Work.thinker_id.in_(tids))))
    pass_ids = list(db.scalars(select(Passage.id).join(Work, Work.id == Passage.work_id).where(Work.thinker_id.in_(tids))))
    work_ids = list(db.scalars(select(Work.id).where(Work.thinker_id.in_(tids))))

    def have(kind: str, ids: list[int]) -> int:
        n = 0
        for i in range(0, len(ids), 500):
            n += db.scalar(select(func.count()).select_from(Embedding).where(
                Embedding.kind == kind, Embedding.model == model, Embedding.ref_id.in_(ids[i:i + 500]))) or 0
        return n

    out["kinds"] = {"chunk": {"total": len(chunk_ids), "indexed": have("chunk", chunk_ids)},
                    "passage": {"total": len(pass_ids), "indexed": have("passage", pass_ids)},
                    "work": {"total": len(work_ids), "indexed": have("work", work_ids)},
                    "thinker": {"total": len(tids), "indexed": have("thinker", tids)}}
    # chunks that have no Passage rows yet count as missing too
    split = db.scalar(select(func.count(func.distinct(Passage.chunk_id))).where(Passage.chunk_id.in_(chunk_ids))) if chunk_ids else 0
    missing = sum(v["total"] - v["indexed"] for v in out["kinds"].values())
    out["missing"] = missing + (1 if chunk_ids and split == 0 else 0)
    out["ready"] = out["missing"] == 0
    return out


def _store(db: Session, kind: str, ref_id: int, vec: np.ndarray, digest: str, model: str):
    e = db.scalar(select(Embedding).where(Embedding.kind == kind, Embedding.ref_id == ref_id, Embedding.model == model))
    if e is None:
        e = Embedding(kind=kind, ref_id=ref_id, model=model)
        db.add(e)
    e.dim, e.vec, e.digest = len(vec), vec.astype(np.float32).tobytes(), digest


def _unit(v: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(v)
    return (v / n).astype(np.float32) if n else v.astype(np.float32)


def build_index(db: Session, project: Project, progress=None) -> dict:
    """Embed everything the project is missing: chunks, passages, works (mean of chunks), thinker voices (mean of works)."""
    t0 = time.time()
    model = embed.embedder().name
    chunks = _chunks(db, project)
    resplit = split_passages(db, chunks)
    db.commit()
    passages = list(db.scalars(select(Passage).where(Passage.chunk_id.in_([c.id for c in chunks])))) if chunks else []
    new = {"chunk": 0, "passage": 0}

    def run(kind: str, items: list[tuple[int, str]]):
        for i in range(0, len(items), BATCH):
            part = items[i:i + BATCH]
            before = db.scalar(select(func.count()).select_from(Embedding).where(
                Embedding.kind == kind, Embedding.model == model, Embedding.ref_id.in_([r for r, _ in part])))
            vecs = embed.ensure(db, kind, part, batch=BATCH)
            new[kind] += len(part) - (before or 0)
            db.commit()
            if progress:
                progress(kind, min(i + BATCH, len(items)), len(items))
        return embed.ensure(db, kind, items, batch=BATCH) if items else {}

    cvecs = run("chunk", [(c.id, c.text) for c in chunks])
    run("passage", [(p.id, p.text) for p in passages])
    # works: mean of their chunks; thinker voices: mean of their works
    by_work: dict[int, list[np.ndarray]] = {}
    for c in chunks:
        if c.id in cvecs:
            by_work.setdefault(c.work_id, []).append(cvecs[c.id])
    wvecs: dict[int, np.ndarray] = {}
    for wid, vs in by_work.items():
        wvecs[wid] = _unit(np.mean(vs, axis=0))
        _store(db, "work", wid, wvecs[wid], f"{len(vs)}", model)
    by_thinker: dict[int, list[np.ndarray]] = {}
    for w in db.scalars(select(Work).where(Work.id.in_(list(wvecs)))) if wvecs else []:
        by_thinker.setdefault(w.thinker_id, []).append(wvecs[w.id])
    for tid, vs in by_thinker.items():
        _store(db, "thinker", tid, _unit(np.mean(vs, axis=0)), f"{len(vs)}", model)
    db.commit()
    return {"model": model, "chunks": len(chunks), "passages": len(passages), "works": len(wvecs),
            "thinkers": len(by_thinker), "chunks_split": resplit, "embedded_new": new,
            "seconds": round(time.time() - t0, 2), "status": status(db, project)}


def ensure_indexed(db: Session, project: Project) -> bool:
    """The lazy path: index whatever is missing before a search. Does nothing in the read-only demo."""
    if demo.is_demo():
        return False
    if status(db, project)["ready"]:
        return False
    build_index(db, project)
    return True


def _read_vectors(db: Session, kind: str, ids: list[int]) -> dict[int, np.ndarray]:
    model = embed.embedder().name
    out: dict[int, np.ndarray] = {}
    for i in range(0, len(ids), 500):
        for e in db.scalars(select(Embedding).where(Embedding.kind == kind, Embedding.model == model,
                                                    Embedding.ref_id.in_(ids[i:i + 500]))):
            out[e.ref_id] = np.frombuffer(e.vec, dtype=np.float32)
    return out


def passage_rows(db: Session, project: Project, thinkers: list[int] | None = None) -> list[dict]:
    tids = thinker_ids(db, project.id)
    if thinkers is not None:
        tids = [t for t in tids if t in thinkers]
    if not tids:
        return []
    q = (select(Passage, TextChunk.page, TextChunk.printed_page, Work.title, Work.year, Work.kind, Work.thinker_id, Thinker.name)
         .join(TextChunk, TextChunk.id == Passage.chunk_id).join(Work, Work.id == Passage.work_id)
         .join(Thinker, Thinker.id == Work.thinker_id).where(Work.thinker_id.in_(tids))
         .order_by(Work.thinker_id, Work.year, Work.id, TextChunk.page, Passage.idx))
    return [{"id": p.id, "chunk_id": p.chunk_id, "work_id": p.work_id, "work": wt, "year": yr, "kind": kd, "thinker_id": tid,
             "thinker": tn, "page": pg, "printed_page": pp, "text": p.text, "start": p.start, "end": p.end}
            for p, pg, pp, wt, yr, kd, tid, tn in db.execute(q)]


def load_units(db: Session, project: Project, thinkers: list[int] | None = None) -> Units:
    rows = passage_rows(db, project, thinkers)
    vecs = _read_vectors(db, "passage", [r["id"] for r in rows])
    missing = [r for r in rows if r["id"] not in vecs]
    if missing:  # model changed or index not built (e.g. demo built elsewhere): compute in memory, store when allowed
        got = embed.ensure(db, "passage", [(r["id"], r["text"]) for r in missing])
        vecs.update(got)
        if not demo.is_demo():
            db.commit()
    keep = [r for r in rows if r["id"] in vecs]
    dim = len(vecs[keep[0]["id"]]) if keep else 1
    m = np.vstack([vecs[r["id"]] for r in keep]) if keep else np.zeros((0, dim), dtype=np.float32)
    return Units(keep, m)


def voice_vectors(db: Session, project: Project) -> dict[int, np.ndarray]:
    tids = thinker_ids(db, project.id)
    vecs = _read_vectors(db, "thinker", tids)
    if len(vecs) < len(tids):  # derive from passages in memory
        u = load_units(db, project)
        for tid in tids:
            idx = [i for i, r in enumerate(u.rows) if r["thinker_id"] == tid]
            if idx and tid not in vecs:
                vecs[tid] = _unit(u.matrix[idx].mean(axis=0))
    return vecs


def work_vectors(units: Units) -> dict[int, np.ndarray]:
    by: dict[int, list[int]] = {}
    for i, r in enumerate(units.rows):
        by.setdefault(r["work_id"], []).append(i)
    return {w: _unit(units.matrix[ix].mean(axis=0)) for w, ix in by.items()}


# ---- cached analyses

def cached(db: Session, project: Project, key: str, compute, extra_sig: str = ""):
    sig = signature(db, project) + extra_sig
    row = db.scalar(select(SemanticCache).where(SemanticCache.project_id == project.id, SemanticCache.key == key))
    if row and row.sig == sig:
        return json.loads(row.payload)
    val = compute()
    if not demo.is_demo():
        if row is None:
            row = SemanticCache(project_id=project.id, key=key)
            db.add(row)
        row.sig, row.payload = sig, json.dumps(val)
        db.commit()
    return val


def cache_get(db: Session, project: Project, key: str):
    row = db.scalar(select(SemanticCache).where(SemanticCache.project_id == project.id, SemanticCache.key == key))
    return json.loads(row.payload) if row else None


def cache_put(db: Session, project: Project, key: str, val):
    row = db.scalar(select(SemanticCache).where(SemanticCache.project_id == project.id, SemanticCache.key == key))
    if row is None:
        row = SemanticCache(project_id=project.id, key=key)
        db.add(row)
    row.sig, row.payload = "", json.dumps(val)
    db.commit()
