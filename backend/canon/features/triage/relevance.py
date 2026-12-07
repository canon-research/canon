"""Relevance to a research question: embedding similarity for the ranked papers, and optional AI judging."""
from __future__ import annotations

import json

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from ... import ai, embed
from ...models import TextChunk, Work
from .models import ExternalPaper
from .util import parse_ref

SYSTEM = ("You judge whether scholarly papers are relevant to a research question. Be strict: a paper is relevant only "
          "if it would help someone investigating that question. Answer with JSON only: a list of objects "
          '{"id": "<paper id>", "relevant": true or false, "score": a number from 0 to 1, "reason": "at most 20 words"}, '
          "one per paper, in any order.")
BATCH = 10


def texts(db: Session, rows: list[dict]) -> dict[str, str]:
    """Title plus abstract for outside papers; title plus the opening pages for held texts."""
    out: dict[str, str] = {}
    ext = {parse_ref(r["ref"])[1]: r for r in rows if not r["in_db"]}
    if ext:
        for p in db.scalars(select(ExternalPaper).where(ExternalPaper.id.in_(list(ext)))):
            out[ext[p.id]["ref"]] = f"{p.title}. {p.abstract or ''}"
    held = {parse_ref(r["ref"])[1]: r for r in rows if r["in_db"]}
    if held:
        first: dict[int, str] = {}
        for wid, page, txt in db.execute(select(TextChunk.work_id, TextChunk.page, TextChunk.text)
                                         .where(TextChunk.work_id.in_(list(held)), TextChunk.page <= 2)
                                         .order_by(TextChunk.work_id, TextChunk.page)):
            first[wid] = (first.get(wid, "") + " " + txt)[:1800]
        for wid, r in held.items():
            out[r["ref"]] = f"{r['title']}. {first.get(wid, '')}"
    for r in rows:
        out.setdefault(r["ref"], r["title"])
    return out


def similarity(db: Session, question: str, rows: list[dict]) -> dict[str, float]:
    """Cosine similarity of each paper's text to the question (vectors cached in the embeddings table)."""
    tx = texts(db, rows)
    ids = {r["ref"]: (-parse_ref(r["ref"])[1] if r["in_db"] else parse_ref(r["ref"])[1]) for r in rows}
    vecs = embed.ensure(db, "paper", [(ids[ref], tx[ref]) for ref in ids])
    q = embed.query_vec(question)
    out = {}
    for ref, i in ids.items():
        v = vecs.get(i)
        out[ref] = round(float(np.dot(v, q)), 4) if v is not None and v.shape == q.shape else 0.0
    return out


def _clean(item: dict, known: set[str]) -> dict | None:
    pid = str(item.get("id", ""))
    if pid not in known:
        return None
    try:
        score = max(0.0, min(1.0, float(item.get("score", 0))))
    except (TypeError, ValueError):
        score = 0.0
    return {"id": pid, "relevant": bool(item.get("relevant")), "score": round(score, 3),
            "reason": str(item.get("reason", ""))[:240]}


def judge(db: Session, question: str, rows: list[dict], sims: dict[str, float], threshold: float,
          budget_usd: float, use_ai: bool = True) -> tuple[dict[str, dict], dict]:
    """Judge papers one batch at a time with ai.run (bulk model), within `budget_usd`. The rule-based fallback marks a
    paper relevant when its similarity reaches `threshold`. Returns ({ref: judgment}, ai meta)."""
    tx = texts(db, rows)
    budget = ai.Budget(cap_usd=budget_usd)
    out: dict[str, dict] = {}
    cost, methods, note = 0.0, set(), ""

    def rule(batch):
        return [{"id": r["ref"], "relevant": sims.get(r["ref"], 0) >= threshold,
                 "score": max(0.0, min(1.0, sims.get(r["ref"], 0))),
                 "reason": f"text similarity {sims.get(r['ref'], 0):.2f} to the question"
                           + (" reaches" if sims.get(r["ref"], 0) >= threshold else " is below") + f" the {threshold:.2f} threshold"}
                for r in batch]

    for i in range(0, len(rows), BATCH):
        batch = rows[i:i + BATCH]
        prompt = (f"Research question: {question}\n\nPapers:\n" + json.dumps(
            [{"id": r["ref"], "title": r["title"], "authors": r["authors"][:4], "year": r["year"],
              "text": tx[r["ref"]][:600]} for r in batch], ensure_ascii=False))
        try:
            res = ai.run(db, "triage.relevance", SYSTEM, prompt, bulk=True, as_json=True, fallback=lambda b=batch: rule(b),
                         budget=budget, max_tokens=1200, use_llm=use_ai)
        except ai.BudgetExceeded:
            note = f"spending cap of ${budget_usd:.2f} reached; the remaining papers were judged by rules"
            use_ai = False
            res = ai.run(db, "triage.relevance", SYSTEM, prompt, fallback=lambda b=batch: rule(b), use_llm=False)
        data = res.data.get("papers") if isinstance(res.data, dict) else res.data
        items = {j["id"]: j for j in (_clean(x, {r["ref"] for r in batch}) for x in (data or []) if isinstance(x, dict)) if j}
        methods.add(res.method)
        cost += res.cost_usd
        note = note or res.note
        for r in batch:
            j = items.get(r["ref"]) or rule([r])[0]
            out[r["ref"]] = {"relevant": j["relevant"], "score": j["score"], "reason": j["reason"], "method": res.method
                             if r["ref"] in items else "heuristic"}
    meta = {"method": "llm" if "llm" in methods else "heuristic", "provider": "", "model": None, "cost_usd": round(cost, 5),
            "note": note}
    if "llm" in methods:
        st = ai.status()
        meta["provider"], meta["model"] = st["provider"], st["bulk_model"]
    else:
        meta["provider"] = "none"
    return out, meta
