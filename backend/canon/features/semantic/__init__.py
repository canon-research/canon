"""Semantic & conceptual layer (DESIGN.md §3.9): embeddings of passages, works and thinker voices; conceptual search;
similarity clusters; voice similarity; top concepts; Defines/Criticizes/Builds on/Answers; tensions and debates.

Everything here works with the built-in lexical embedder and without an AI provider; AI only refines (relations,
tension judgments) and is always labelled. Vectors live in canon.embed's table; passages in `passages`.
"""
from __future__ import annotations

import hashlib
import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ... import ai, demo, embed
from ...deps import get_db
from ...models import TextChunk, Thinker, Work
from ..projects import Project, current_project, require_thinker, thinker_ids
from . import cluster, concepts, index, tension
from . import search as searchmod
from .models import Passage, SemanticCache  # noqa: F401  (registers the tables)
from .textutil import slugify

router = APIRouter(prefix="/api/semantic", tags=["semantic"])

# Example searches written for the optional sample corpus: offered only when it is loaded in the project (they are
# also the only free-text searches the static demo can answer). Any other project gets its own top concepts.
# (slug, query, anchor thinker surname or None, weight). Presets whose anchor is not in the project are skipped.
SAMPLE_EXAMPLES = [
    ("credit-as-obligation", "credit as a moral obligation between lender and borrower", None, 0.0),
    ("rent-and-the-courts", "how courts made rent a calculable claim on land", None, 0.0),
    ("state-fiscal-capacity", "borrowing, taxation and the capacity of the state", None, 0.0),
    ("market-dependence-the-way-okafor", "market dependence of households and states", "Okafor", 0.4),
    ("market-institution-the-way-vance", "the market as an institution that depends on political support", "Vance", 0.4),
    ("revising-an-earlier-argument", "I now think my earlier account was mistaken", None, 0.0),
    ("coercion-and-debt", "debt enforced by coercion rather than reciprocity", None, 0.0),
]


def _csv_ints(v: Optional[str]) -> list[int] | None:
    return [int(x) for x in v.split(",") if x.strip().isdigit()] if v else None


def presets(db: Session, project: Project) -> list[dict]:
    names = {t.id: t.name for t in db.scalars(select(Thinker).where(Thinker.id.in_(thinker_ids(db, project.id))))}
    from ... import sample

    out = []
    for slug, q, who, w in (SAMPLE_EXAMPLES if sample.loaded(db, project.id) else []):
        tid = None
        if who:
            tid = next((i for i, n in names.items() if n.lower().startswith(who.lower())), None)
            if tid is None:
                continue
        out.append({"slug": slug, "q": q, "anchor": tid, "anchor_name": names.get(tid), "weight": w})
    if len(out) < 4:  # other corpora: suggest the project's own top concepts
        for c in concepts.top_concepts(db, project, None, 6)["concepts"]:
            out.append({"slug": c["slug"], "q": c["term"], "anchor": None, "anchor_name": None, "weight": 0.0})
            if len(out) >= 6:
                break
    return out


def resolve_preset(db: Session, project: Project, slug: str) -> dict | None:
    for p in presets(db, project):
        if p["slug"] == slug:
            return p
    for c in concepts.top_concepts(db, project, None, 60)["concepts"]:
        if c["slug"] == slug:
            return {"slug": slug, "q": c["term"], "anchor": None, "anchor_name": None, "weight": 0.0}
    for t in thinker_ids(db, project.id):
        for c in concepts.top_concepts(db, project, t, 30)["concepts"]:
            if c["slug"] == slug:
                return {"slug": slug, "q": c["term"], "anchor": None, "anchor_name": None, "weight": 0.0}
    return None


@router.get("/status")
def get_status(project: Project = Depends(current_project), db: Session = Depends(get_db)):
    return index.status(db, project)


@router.post("/index")
def post_index(project: Project = Depends(current_project), db: Session = Depends(get_db)):
    """Build or refresh the index for the project: passages, then vectors for chunks, passages, works and thinker voices."""
    return index.build_index(db, project)


@router.get("/presets")
def get_presets(project: Project = Depends(current_project), db: Session = Depends(get_db)):
    index.ensure_indexed(db, project)
    return {"presets": presets(db, project), "model": embed.info()}


@router.get("/search")
def get_search(q: str = "", preset: str = "", anchor: Optional[int] = None, weight: float = Query(0.35, ge=0, le=1),
               thinkers: Optional[str] = None, year_from: Optional[int] = None, year_to: Optional[int] = None,
               kinds: Optional[str] = None, limit: int = Query(20, ge=1, le=100), exclude_anchor: bool = True,
               project: Project = Depends(current_project), db: Session = Depends(get_db)):
    if preset:
        p = resolve_preset(db, project, preset)
        if not p:
            raise HTTPException(404, "unknown preset search")
        q, anchor, weight = p["q"], p["anchor"], p["weight"]
    if anchor is not None:
        require_thinker(db, project, anchor)
    if not q.strip() and anchor is None:
        raise HTTPException(400, "give a query, a thinker to anchor on, or both")
    res = searchmod.search(db, project, q, anchor=anchor, weight=weight, thinkers=_csv_ints(thinkers), year_from=year_from,
                           year_to=year_to, kinds=[k for k in (kinds or "").split(",") if k] or None, limit=limit,
                           exclude_anchor=exclude_anchor)
    res["preset"] = preset or None
    return res


@router.get("/passages/{pid}/similar")
def get_similar(pid: int, limit: int = Query(8, ge=1, le=50), other_thinkers: bool = False,
                project: Project = Depends(current_project), db: Session = Depends(get_db)):
    res = searchmod.similar(db, project, pid, limit=limit, other_thinkers=other_thinkers)
    if res is None:
        raise HTTPException(404, "passage not found in this project")
    return res


@router.get("/clusters")
def get_clusters(level: str = Query("works", pattern="^(works|passages)$"), k: Optional[int] = Query(None, ge=1, le=40),
                 project: Project = Depends(current_project), db: Session = Depends(get_db)):
    return index.cached(db, project, f"clusters:{level}:{k or 'auto'}", lambda: cluster.clusters(db, project, level, k))


@router.get("/voices")
def get_voices(project: Project = Depends(current_project), db: Session = Depends(get_db)):
    return index.cached(db, project, "voices", lambda: cluster.voices(db, project))


@router.get("/concepts")
def get_concepts(thinker_id: Optional[int] = None, top: int = Query(20, ge=1, le=100),
                 project: Project = Depends(current_project), db: Session = Depends(get_db)):
    if thinker_id is not None:
        require_thinker(db, project, thinker_id)
    index.ensure_indexed(db, project)
    return index.cached(db, project, f"concepts:{thinker_id or 'all'}:{top}", lambda: concepts.top_concepts(db, project, thinker_id, top))


def _refined(db: Session, project: Project, tid: int, rel: dict) -> tuple[dict, dict | None]:
    stored = index.cache_get(db, project, f"relations_ai:{tid}")
    if not stored:
        return rel, None
    labels = stored["labels"]
    items = [i for r in rel.values() for i in r["items"]]
    fresh: dict[str, list[dict]] = {k: [] for k in rel}
    for it in items:
        lab = labels.get(_rk(it))
        if lab is None:
            fresh[next(k for k, r in rel.items() if it in r["items"])].append(it)
            continue
        if lab["relation"] in fresh:
            fresh[lab["relation"]].append({**it, "target": lab.get("target") or it["target"], "method": "llm", "confidence": 0.8})
    out = {}
    for k, its in fresh.items():
        tg: dict[str, int] = {}
        for i in its:
            tg[i["target"] or "(unnamed)"] = tg.get(i["target"] or "(unnamed)", 0) + 1
        out[k] = {"label": rel[k]["label"], "count": len(its), "targets": len(tg), "items": its,
                  "by_target": [{"target": t, "n": n} for t, n in sorted(tg.items(), key=lambda x: (-x[1], x[0]))[:10]]}
    return out, stored.get("meta")


def _rk(it: dict) -> str:
    return f"{it['passage_id']}|{it['sentence'][:60]}"


@router.get("/thinkers/{tid}/ideas")
def get_ideas(tid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    """Everything for the thinker's Ideas tab in one response."""
    t = require_thinker(db, project, tid)
    index.ensure_indexed(db, project)
    rel = index.cached(db, project, f"relations:{tid}", lambda: concepts.relations(db, project, tid))
    rel, rel_meta = _refined(db, project, tid, rel)
    deb = index.cached(db, project, f"debates:{tid}", lambda: tension.debates(db, project, tid))
    return {"thinker": {"id": t.id, "name": t.name}, "model": embed.info(), "relations": rel,
            "relations_ai": rel_meta or {"method": "heuristic", "provider": "none", "model": None, "cost_usd": 0, "note": "rule-based patterns"},
            "debates": deb["debates"], "summary": deb["summary"], "research_changes": deb["research_changes"],
            "tensions": tension.tensions(db, project, tid, 30),
            "concepts": concepts.top_concepts(db, project, tid, 12)["concepts"]}


class BudgetIn(BaseModel):
    budget_usd: float = 0.5


@router.post("/thinkers/{tid}/tensions/judge")
def post_judge(tid: int, body: BudgetIn | None = None, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    require_thinker(db, project, tid)
    res = tension.judge(db, project, tid, budget_usd=(body.budget_usd if body else 0.5))
    return {**res, "tensions": tension.tensions(db, project, tid, 30)}


RELATION_SYSTEM = ("You label sentences from an author's own texts. For each numbered sentence decide whether it DEFINES a concept "
                   "the author coins or defines, CRITICIZES a view or author, BUILDS ON another author or idea, ANSWERS an objection or "
                   'author, or none. Reply as JSON: [{"i": number, "relation": "defines"|"criticizes"|"builds_on"|"answers"|"none", '
                   '"target": "the concept or author, short"}].')


@router.post("/thinkers/{tid}/relations/refine")
def post_refine(tid: int, body: BudgetIn | None = None, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    """AI pass over the rule-based hits: confirms, re-labels or drops them and names the target. Bulk model, capped spend."""
    require_thinker(db, project, tid)
    rel = concepts.relations(db, project, tid)
    items = [i for r in rel.values() for i in r["items"]][:60]
    budget = ai.Budget(cap_usd=body.budget_usd if body else 0.5)
    numbered = "\n".join(f"{n}. {it['sentence'][:400]}" for n, it in enumerate(items))
    res = ai.run(db, "semantic.relations", RELATION_SYSTEM, numbered, bulk=True, as_json=True, budget=budget, max_tokens=2500,
                 fallback=lambda: [])
    meta = res.as_dict()
    labels = {}
    if res.method == "llm" and isinstance(res.data, list):
        for row in res.data:
            try:
                it = items[int(row["i"])]
            except (KeyError, ValueError, IndexError, TypeError):
                continue
            r = row.get("relation")
            labels[_rk(it)] = {"relation": r if r in rel else "none", "target": str(row.get("target") or "")[:80]}
        index.cache_put(db, project, f"relations_ai:{tid}", {"labels": labels, "meta": meta})
    return {"ai": meta, "labelled": len(labels), "considered": len(items), "spent_usd": round(budget.spent_usd, 4)}


# ---------------------------------------------------------------- hooks

def _pkey(db: Session, passage_id: int) -> dict | None:
    row = db.execute(select(Passage, Work.sha256, TextChunk.page).join(Work, Work.id == Passage.work_id)
                     .join(TextChunk, TextChunk.id == Passage.chunk_id).where(Passage.id == passage_id)).first()
    return {"work": row[1], "page": row[2], "idx": row[0].idx} if row else None


def _pid(db: Session, key: dict) -> int | None:
    return db.scalar(select(Passage.id).join(Work, Work.id == Passage.work_id).join(TextChunk, TextChunk.id == Passage.chunk_id)
                     .where(Work.sha256 == key.get("work"), TextChunk.page == key.get("page"), Passage.idx == key.get("idx")))


def export_project(db: Session, project_id: int) -> dict:
    """AI judgments and relation refinements (vectors and passages are rebuilt from the texts on import)."""
    out = {"judgments": [], "relations": []}
    for row in db.scalars(select(SemanticCache).where(SemanticCache.project_id == project_id)):
        kind, _, tid = row.key.partition(":")
        if kind not in ("judgments", "relations_ai") or not tid.isdigit():
            continue
        name = db.get(Thinker, int(tid))
        if not name:
            continue
        data = json.loads(row.payload)
        if kind == "judgments":
            for pair, val in data.items():
                a, _, b = pair.partition("-")
                ka, kb = _pkey(db, int(a)), _pkey(db, int(b))
                if ka and kb:
                    out["judgments"].append({"thinker": name.name, "early": ka, "late": kb, **val})
        else:
            for k, val in data["labels"].items():
                pid, _, sent = k.partition("|")
                pk = _pkey(db, int(pid))
                if pk:
                    out["relations"].append({"thinker": name.name, "passage": pk, "sentence": sent, "meta": data.get("meta"), **val})
    return out


def import_project(db: Session, project_id: int, data: dict, ctx) -> None:
    from ..projects import Project as P

    project = db.get(P, project_id)
    if project is None or not (data.get("judgments") or data.get("relations")):
        return
    index.split_passages(db, index._chunks(db, project))
    per: dict[int, dict] = {}
    for j in data.get("judgments") or []:
        tid, a, b = ctx.thinker(j.get("thinker")), _pid(db, j["early"]), _pid(db, j["late"])
        if tid and a and b:
            per.setdefault(tid, {})[f"{a}-{b}"] = {k: j[k] for k in ("tension", "kind", "explanation", "ai") if k in j}
    for tid, val in per.items():
        index.cache_put(db, project, f"judgments:{tid}", val)
    rel: dict[int, dict] = {}
    for r in data.get("relations") or []:
        tid, pid = ctx.thinker(r.get("thinker")), _pid(db, r["passage"])
        if tid and pid:
            d = rel.setdefault(tid, {"labels": {}, "meta": r.get("meta")})
            d["labels"][f"{pid}|{r['sentence']}"] = {"relation": r["relation"], "target": r.get("target", "")}
    for tid, val in rel.items():
        index.cache_put(db, project, f"relations_ai:{tid}", val)


def seed_demo(db: Session, project_id: int) -> None:
    """Index the sample corpus with the built-in embedder and precompute everything the pages read."""
    project = db.get(Project, project_id)
    index.build_index(db, project)
    cluster_levels = [("works", None), ("passages", None)]
    for lvl, k in cluster_levels:
        index.cached(db, project, f"clusters:{lvl}:auto", lambda lvl=lvl, k=k: cluster.clusters(db, project, lvl, k))
    index.cached(db, project, "voices", lambda: cluster.voices(db, project))
    index.cached(db, project, "concepts:all:20", lambda: concepts.top_concepts(db, project, None, 20))
    for tid in thinker_ids(db, project_id):
        index.cached(db, project, f"concepts:{tid}:20", lambda tid=tid: concepts.top_concepts(db, project, tid, 20))
        index.cached(db, project, f"relations:{tid}", lambda tid=tid: concepts.relations(db, project, tid))
        index.cached(db, project, f"tensions:{tid}", lambda tid=tid: tension.detect(db, project, tid, 60))
        index.cached(db, project, f"debates:{tid}", lambda tid=tid: tension.debates(db, project, tid))
    db.commit()


def static_paths(db: Session, project_id: int) -> list[str]:
    project = db.get(Project, project_id)
    paths = ["/semantic/status", "/semantic/presets", "/semantic/clusters?level=works", "/semantic/clusters?level=passages",
             "/semantic/voices", "/semantic/concepts?top=20"]
    tids = thinker_ids(db, project_id)
    for t in tids:
        paths += [f"/semantic/thinkers/{t}/ideas", f"/semantic/concepts?thinker_id={t}&top=20"]
    slugs = [p["slug"] for p in presets(db, project)]
    slugs += [c["slug"] for c in concepts.top_concepts(db, project, None, 20)["concepts"][:12]]
    for t in tids:  # the clickable concepts on each Ideas tab show 12; keep the demo small and precompute the first six
        slugs += [c["slug"] for c in concepts.top_concepts(db, project, t, 12)["concepts"][:6]]
    similar_ids: list[int] = []
    for s in dict.fromkeys(slugs):
        paths.append(f"/semantic/search?preset={s}")
        p = resolve_preset(db, project, s)
        if p and s in [x["slug"] for x in presets(db, project)]:
            res = searchmod.search(db, project, p["q"], anchor=p["anchor"], weight=p["weight"], limit=20)
            similar_ids += [r["passage_id"] for r in res["results"][:3]]
    for pid in dict.fromkeys(similar_ids):
        paths.append(f"/semantic/passages/{pid}/similar")
    return paths
