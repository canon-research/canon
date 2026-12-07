"""Tension detection inside one thinker's corpus, AI judging with a rule-based fallback, and debates
("where the position moved"), plus the reconciliation with the user's own hypotheses when that feature exists."""
from __future__ import annotations

import json
import math
import re
from collections import Counter

import numpy as np
from sqlalchemy.orm import Session

from ... import ai, embed
from ..projects import Project
from . import index
from .cluster import label_clusters
from .search import best_sentence
from .textutil import sentences

# cues that a later text revises an earlier one (strong), and generic contrast / negation markers (weak)
SHIFT = [re.compile(p, re.I) for p in [
    r"\bno longer\b", r"\bI now (?:think|believe|see|hold|take|read|regard|doubt)\b", r"\bI have come to\b", r"\brevis(?:e|ed|es|ion|ing)\b",
    r"\bcontrary to my (?:earlier|earlier|previous|own)\b", r"\bI was (?:wrong|mistaken)\b", r"\bI had (?:treated|read|assumed|argued|taken|underestimated)\b",
    r"\breconsider(?:ed|ing)?\b", r"\bmy (?:earlier|earlier|previous|first) (?:account|argument|view|claim|book|study)\b",
    r"\bI (?:earlier|previously|once) (?:argued|claimed|held|thought)\b", r"\bneeds? to be restated\b", r"\bI overstated\b", r"\bcorrect(?:ion|s|ed)? (?:to )?my\b", r"\bnow appears? to me\b", r"\bI would now\b"]]
CONTRAST = [re.compile(p, re.I) for p in [
    r"\bhowever\b", r"\bbut\b", r"\brather than\b", r"\bcontrary\b", r"\binstead\b", r"\bwhereas\b", r"\bnot merely\b",
    r"\bfar from\b", r"\bcuts both ways\b", r"\bcomplicates\b", r"\bon the contrary\b", r"\bnevertheless\b", r"\bin fact\b", r"\bnot (?:a|an|the|simply|only)\b"]]
NEG = re.compile(r"\b(?:not|never|no|neither|nor|cannot|without|fails?|rejects?|denies|deny|false|wrong)\b", re.I)

MIN_SIM = 0.08
MAX_PER_PASSAGE = 3


FIRST = re.compile(r"\b(?:I|my|me|mine)\b")


def cues(text: str) -> dict:
    # revision cues count only when the author speaks in the first person (or says "no longer")
    first = bool(FIRST.search(text))
    shift = [m.group(0) for p in SHIFT for m in [p.search(text)] if m and (first or "no longer" in m.group(0).lower())]
    contrast = [m.group(0) for p in CONTRAST for m in [p.search(text)] if m]
    return {"shift": shift, "contrast": contrast, "neg": len(NEG.findall(text))}


def cue_strength(early: str, late: str) -> tuple[float, str, list[str]]:
    ce, cl = cues(early), cues(late)
    strong = len(cl["shift"]) + 0.5 * len(ce["shift"])
    weak = min(3, len(cl["contrast"]) + len(ce["contrast"]))
    asym = abs(ce["neg"] - cl["neg"])
    strength = min(1.0, (0.7 if strong else 0.0) + 0.1 * min(strong, 2) + 0.08 * weak + 0.03 * min(asym, 3))
    found = cl["shift"] + ce["shift"] + cl["contrast"][:2] + ce["contrast"][:2]
    if strong:
        kind = "shift"
    elif asym >= 2 and weak:
        kind = "contradiction"
    elif weak:
        kind = "qualification"
    else:
        kind = "contradiction" if asym >= 2 else "qualification"
        strength *= 0.6
    return strength, kind, list(dict.fromkeys(f.lower() for f in found))


def explain(kind: str, found: list[str], ya, yb, sim: float) -> str:
    gap = f"{ya} to {yb}" if ya and yb and ya != yb else "across texts"
    cue = (" Cues: " + ", ".join(f"“{f}”" for f in found[:4]) + ".") if found else ""
    what = {"shift": "the later text revises or withdraws what the earlier one argued",
            "contradiction": "the two passages treat the same topic with opposed claims",
            "qualification": "the later passage qualifies or complicates the earlier claim"}[kind]
    return f"Same topic (similarity {sim:.2f}), {gap}: {what}.{cue}"


def _order(a: dict, b: dict) -> tuple[dict, dict]:
    ka, kb = (a["year"] or 0, a["work_id"], a["page"], a["id"]), (b["year"] or 0, b["work_id"], b["page"], b["id"])
    return (a, b) if ka <= kb else (b, a)


def detect(db: Session, project: Project, thinker_id: int, limit: int = 40) -> list[dict]:
    index.ensure_indexed(db, project)
    u = index.load_units(db, project, [thinker_id])
    n = len(u.rows)
    if n < 2:
        return []
    sims = u.matrix @ u.matrix.T
    works = np.array([r["work_id"] for r in u.rows])
    sims[works[:, None] == works[None, :]] = -1.0  # only pairs from different texts
    seen: dict[tuple[int, int], float] = {}
    for i in range(n):
        for j in np.argsort(-sims[i])[:MAX_PER_PASSAGE]:
            if sims[i, j] >= MIN_SIM:
                seen[(min(i, int(j)), max(i, int(j)))] = float(sims[i, j])
    pairs = []
    for (i, j), sim in seen.items():
        early, late = _order(u.rows[i], u.rows[j])
        strength, kind, found = cue_strength(early["text"], late["text"])
        if strength < 0.3:
            continue
        gap = abs((late["year"] or 0) - (early["year"] or 0))
        score = sim * strength * (1 + min(gap, 30) / 30)
        pairs.append({"early": early, "late": late, "similarity": round(sim, 4), "cue_strength": round(strength, 3),
                      "year_gap": gap, "score": round(score, 4), "kind": kind, "cues": found,
                      "explanation": explain(kind, found, early["year"], late["year"], sim)})
    pairs.sort(key=lambda p: (-p["score"], p["early"]["id"], p["late"]["id"]))
    pairs = pairs[:limit]
    for p in pairs:
        for side, other in (("early", "late"), ("late", "early")):
            r = p[side]
            ov = u.matrix[u.index_of()[p[other]["id"]]]
            r["highlight"] = _stance_sentence(r["text"], ov)
    return [_slim(p) for p in pairs]


def _stance_sentence(text: str, other_vec: np.ndarray) -> dict:
    """The sentence carrying the stance cue (a revision phrase first, then a contrast marker); else the closest to the other passage."""
    sents = [s for s in sentences(text) if len(s[2]) >= 40]
    for pats in (SHIFT, CONTRAST):
        hit = [s for s in sents if any(p.search(s[2]) for p in pats)]
        if hit:
            s, e, tx = hit[0]
            return {"start": s, "end": e, "sentence": tx}
    return best_sentence(text, other_vec)


def _slim(p: dict) -> dict:
    def side(r):
        return {k: r[k] for k in ("id", "work_id", "work", "year", "page", "printed_page", "text", "highlight")}
    return {"id": f"{p['early']['id']}-{p['late']['id']}", "early": side(p["early"]), "late": side(p["late"]),
            **{k: p[k] for k in ("similarity", "cue_strength", "year_gap", "score", "kind", "cues", "explanation")}}


# ---------------------------------------------------------------- AI judgment

JUDGE_SYSTEM = ("You compare two passages from one author's own texts, written in different years. Decide whether they are in "
                "tension: does the author hold a different or opposed position in the later passage? Reply as JSON: "
                '{"tension": true|false, "kind": "contradiction"|"shift"|"qualification", "explanation": "one or two sentences"}.')


def judge(db: Session, project: Project, thinker_id: int, top: int = 8, budget_usd: float = 0.5) -> dict:
    """Ask the model about the strongest candidate pairs; stores answers (AI ones only) so the list can show them."""
    pairs = detect(db, project, thinker_id)[:top]
    stored = index.cache_get(db, project, f"judgments:{thinker_id}") or {}
    budget = ai.Budget(cap_usd=budget_usd)
    meta = None
    done = 0
    for p in pairs:
        prompt = (f"Earlier passage ({p['early']['year']}):\n{p['early']['text'][:1200]}\n\nLater passage ({p['late']['year']}):\n"
                  f"{p['late']['text'][:1200]}\n\nReturn only the JSON object.")
        res = ai.run(db, "semantic.tension", JUDGE_SYSTEM, prompt, bulk=False, as_json=True, budget=budget, max_tokens=300,
                     fallback=lambda p=p: {"tension": True, "kind": p["kind"], "explanation": p["explanation"]})
        meta = res.as_dict()
        if res.method != "llm" or not isinstance(res.data, dict):
            continue
        stored[p["id"]] = {"tension": bool(res.data.get("tension", True)),
                           "kind": res.data.get("kind") if res.data.get("kind") in ("contradiction", "shift", "qualification") else p["kind"],
                           "explanation": str(res.data.get("explanation", ""))[:500], "ai": meta}
        done += 1
    if done:
        index.cache_put(db, project, f"judgments:{thinker_id}", stored)
    return {"judged": done, "considered": len(pairs), "ai": meta, "spent_usd": round(budget.spent_usd, 4)}


def tensions(db: Session, project: Project, thinker_id: int, limit: int = 40) -> list[dict]:
    pairs = index.cached(db, project, f"tensions:{thinker_id}", lambda: detect(db, project, thinker_id, 60))
    stored = index.cache_get(db, project, f"judgments:{thinker_id}") or {}
    out = []
    for p in pairs:
        j = stored.get(p["id"])
        if j:
            p = {**p, "kind": j["kind"], "explanation": j["explanation"], "judged_by": "ai", "ai": j["ai"], "is_tension": j["tension"]}
        else:
            p = {**p, "judged_by": "rules", "ai": {"method": "heuristic", "provider": "none", "model": None, "cost_usd": 0, "note": "rule-based cues"},
                 "is_tension": True}
        out.append(p)
    return [p for p in out if p["is_tension"]][:limit]


# ---------------------------------------------------------------- debates

MAX_DEBATES = 8


def _group_pairs(vecs: np.ndarray, threshold: float) -> list[list[int]]:
    """Average-link grouping of tension pairs by the vectors of their passages: pairs about the same topic go together."""
    groups = [[i] for i in range(len(vecs))]
    cents = [vecs[i] for i in range(len(vecs))]
    while len(groups) > 1:
        m = np.vstack(cents)
        s = m @ m.T
        np.fill_diagonal(s, -1)
        i, j = np.unravel_index(int(np.argmax(s)), s.shape)
        if s[i, j] < threshold:
            break
        i, j = min(i, j), max(i, j)
        groups[i] += groups[j]
        v = vecs[groups[i]].mean(axis=0)
        cents[i] = v / (np.linalg.norm(v) or 1)
        del groups[j], cents[j]
    return groups


def debates(db: Session, project: Project, thinker_id: int) -> dict:
    """Group tensions on the same topic into debates and show earlier -> later positions with years."""
    ts = [t for t in tensions(db, project, thinker_id) if t["kind"] == "shift" or t["cue_strength"] >= 0.5]
    u = index.load_units(db, project, [thinker_id])
    pos = u.index_of()
    groups: list[list[int]] = []
    if ts:
        pv = np.vstack([(u.matrix[pos[t["early"]["id"]]] + u.matrix[pos[t["late"]["id"]]]) for t in ts])
        pv = pv / np.clip(np.linalg.norm(pv, axis=1, keepdims=True), 1e-9, None)
        groups = _group_pairs(pv, 0.62 if embed.info()["semantic"] else 0.45)
    texts = [r["text"] for r in u.rows]
    out = []
    for g in groups:
        gt = [ts[i] for i in g]
        ids = {t["early"]["id"] for t in gt} | {t["late"]["id"] for t in gt}
        by_work: dict[int, dict] = {}
        for t in gt:
            for side in ("early", "late"):
                s = t[side]
                cur = by_work.get(s["work_id"])
                if cur is None or t["score"] > cur["score"]:
                    by_work[s["work_id"]] = {**{k: s[k] for k in ("id", "work_id", "work", "year", "page", "printed_page", "text")},
                                              "sentence": s["highlight"]["sentence"], "score": t["score"], "role": side}
        positions = sorted(by_work.values(), key=lambda p: (p["year"] or 0, p["work_id"]))
        kinds = Counter(t["kind"] for t in gt)
        shifts = len({(t["early"]["work_id"], t["late"]["work_id"]) for t in gt if t["kind"] == "shift"})
        lab = _topic(texts, [i for i, r in enumerate(u.rows) if r["id"] in ids])
        out.append({"label": lab, "years": sorted({p["year"] for p in positions if p["year"]}), "positions": positions,
                    "passages": len(ids), "tensions": len(gt), "shifts": shifts, "kinds": dict(kinds),
                    "moved": shifts > 0 and len(positions) >= 2,
                    "from": positions[0] if positions else None, "to": positions[-1] if positions else None,
                    "score": round(sum(t["score"] for t in gt), 3), "passage_ids": sorted(ids)})
    out.sort(key=lambda d: (-d["score"], d["label"]))
    out = out[:MAX_DEBATES]
    for i, d in enumerate(out, 1):
        d["number"] = i
    changes = research_changes(db, project, out, u)
    works = len({r["work_id"] for r in u.rows})
    return {"debates": out, "summary": {"debates": len(out), "positions": sum(len(d["positions"]) for d in out), "works": works,
                                         "shifts": sum(d["shifts"] for d in out)},
            "research_changes": changes}


def _topic(texts: list[str], idx: list[int]) -> str:
    labels = np.zeros(len(texts), dtype=int)
    labels[idx] = 1
    terms = label_clusters(texts, labels, 2)[1]
    return ", ".join(terms[:3]) or "untitled debate"


# ---------------------------------------------------------------- our own research

def _hypothesis_statements(db: Session, project: Project) -> list[dict] | None:
    """Statements of the project's hypotheses, or None when the hypotheses feature is not installed."""
    try:
        import importlib

        mod = importlib.import_module("canon.features.hypotheses")
    except Exception:
        return None
    model = getattr(mod, "Hypothesis", None) or getattr(getattr(mod, "models", None), "Hypothesis", None)
    if model is None:
        return None
    from sqlalchemy import select

    try:
        q = select(model)
        if hasattr(model, "project_id"):
            q = q.where(model.project_id == project.id)
        rows = list(db.scalars(q))
    except Exception:
        return None
    out = []
    for h in rows:
        text = next((getattr(h, a) for a in ("statement", "claim", "text", "title") if getattr(h, a, None)), "")
        if text:
            out.append({"id": getattr(h, "id", None), "statement": str(text), "title": str(getattr(h, "title", "") or "")[:120]})
    return out


def research_changes(db: Session, project: Project, debs: list[dict], units) -> dict:
    hyps = _hypothesis_statements(db, project)
    if hyps is None:
        return {"available": False, "items": [], "note": "The hypotheses feature is not installed."}
    if not hyps or not debs:
        return {"available": True, "items": [], "note": "No hypotheses to compare with yet." if not hyps else ""}
    hv = embed.embed_texts([h["statement"] for h in hyps])
    pos = units.index_of()
    items = []
    for d in debs:
        if not d["moved"] or not d["from"] or not d["to"]:
            continue
        ef = d["from"]["id"]
        lt = d["to"]["id"]
        sims_e = hv @ units.matrix[pos[ef]]
        sims_l = hv @ units.matrix[pos[lt]]
        for hi, h in enumerate(hyps):
            best = max(sims_e[hi], sims_l[hi])
            if best < 0.12:
                continue
            side = "earlier" if sims_e[hi] >= sims_l[hi] else "later"
            msg = (f"Your hypothesis sits closer to the {side} position ({d['from']['year'] if side == 'earlier' else d['to']['year']}). "
                   + ("The author later revised it, so check whether your claim still holds against the revision." if side == "earlier"
                      else "It matches where the author ended up; check it against the earlier position the author gave up."))
            items.append({"debate": d["number"], "debate_label": d["label"], "hypothesis_id": h["id"], "statement": h["statement"],
                          "closer_to": side, "similarity": round(float(best), 3), "message": msg})
    items.sort(key=lambda i: -i["similarity"])
    return {"available": True, "items": items[:8], "note": ""}
