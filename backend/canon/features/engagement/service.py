"""Engagement judgments: gather evidence, classify (rules or AI), store, and read back."""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ... import ai
from ...models import CitationEvent, CitedWork, Person, TextChunk, Thinker, Work
from ..projects import Project, thinker_ids
from . import rules
from .models import EngagementHistory, EngagementJudgment, EngagementSchema, now
from .rules import NA, Passage

MAX_PASSAGES = 12  # passages shown to a language model for one person
MAX_WORKS = 6      # cited works judged separately by a language model, per person


# ---------------------------------------------------------------- schemas

def ensure_schemas(db: Session, project_id: int) -> EngagementSchema:
    """The project's active schema; creates the default one on first use."""
    rows = db.scalars(select(EngagementSchema).where(EngagementSchema.project_id == project_id).order_by(EngagementSchema.id)).all()
    if not rows:
        d = rules.default_schema()
        s = EngagementSchema(project_id=project_id, name=d["name"], depths=json.dumps(d["depths"]),
                             relations=json.dumps(d["relations"]), is_default=True, is_active=True)
        db.add(s)
        db.flush()
        return s
    active = next((r for r in rows if r.is_active), None)
    if active is None:
        active = rows[0]
        active.is_active = True
        db.flush()
    return active


def schema_out(s: EngagementSchema) -> dict:
    return {"id": s.id, "name": s.name, "is_default": s.is_default, "is_active": s.is_active,
            "depths": s.depth_list() + [rules.NA_DEPTH],
            "relations": [{"key": r["key"], "label": r["label"], "cues": r.get("cues", [])} for r in s.relation_list()]}


def depth_label(depths: list[dict], key: str) -> str:
    for d in depths:
        if d["key"] == key:
            return d["label"]
    return key.replace("_", " ").capitalize()


# ---------------------------------------------------------------- evidence

def passages_for(db: Session, thinker: Thinker, person_ids: list[int] | None = None) -> dict[int, list[Passage]]:
    q = (select(CitationEvent, Work).join(Work, Work.id == CitationEvent.work_id)
         .where(Work.thinker_id == thinker.id, CitationEvent.status != "rejected", CitationEvent.person_id.is_not(None),
                CitationEvent.person_id != thinker.person_id)
         .order_by(Work.year, Work.id, CitationEvent.page, CitationEvent.id))
    if person_ids is not None:
        q = q.where(CitationEvent.person_id.in_(person_ids))
    out: dict[int, list[Passage]] = defaultdict(list)
    for e, w in db.execute(q):
        out[e.person_id].append(Passage(e.id, w.id, w.year, e.page, None, e.location, e.form, e.snippet or "", e.note_text,
                                        e.cited_work_id, w.title))
    return out


def printed_pages(db: Session, items: list[tuple[int, int]]) -> dict[tuple[int, int], str | None]:
    if not items:
        return {}
    wids = {w for w, _ in items}
    rows = db.execute(select(TextChunk.work_id, TextChunk.page, TextChunk.printed_page).where(TextChunk.work_id.in_(wids)))
    want = set(items)
    return {(w, p): pp for w, p, pp in rows if (w, p) in want}


def passage_out(p: Passage, printed: dict) -> dict:
    return {"event_id": p.event_id, "work_id": p.work_id, "work_title": p.title, "year": p.year, "page": p.page,
            "printed_page": printed.get((p.work_id, p.page)), "location": p.location, "form": p.form,
            "snippet": p.snippet, "note_text": p.note_text}


def thinker_surname(t: Thinker) -> str:
    return t.name.split(",")[0].strip()


# ---------------------------------------------------------------- storing judgments

def _snap(j: EngagementJudgment) -> dict:
    return {"depth": j.depth, "relations": j.relation_list(), "rationale": j.rationale, "summary": j.summary,
            "status": j.status}


def find_judgment(db: Session, project_id: int, schema_id: int, thinker_id: int, person_id: int, cited_work_id: int | None):
    q = select(EngagementJudgment).where(
        EngagementJudgment.project_id == project_id, EngagementJudgment.schema_id == schema_id,
        EngagementJudgment.thinker_id == thinker_id, EngagementJudgment.person_id == person_id)
    q = q.where(EngagementJudgment.cited_work_id.is_(None) if cited_work_id is None else EngagementJudgment.cited_work_id == cited_work_id)
    return db.scalar(q.limit(1))


def store_auto(db: Session, project: Project, schema: EngagementSchema, thinker_id: int, person_id: int,
               cited_work_id: int | None, res: dict, method: str, model: str = "", cost: float = 0.0) -> str:
    """Write an automatic judgment. A judgment a human has set is never touched. Returns what happened."""
    j = find_judgment(db, project.id, schema.id, thinker_id, person_id, cited_work_id)
    if j is not None and j.status == "human":
        return "kept_human"
    before = _snap(j) if j else {}
    action = "rerun" if j else "created"
    if j is None:
        j = EngagementJudgment(project_id=project.id, schema_id=schema.id, thinker_id=thinker_id, person_id=person_id,
                               cited_work_id=cited_work_id)
        db.add(j)
    j.depth, j.relations = res["depth"], json.dumps(res["relations"])
    j.rationale, j.summary, j.evidence = res["rationale"], res["summary"], json.dumps(res["evidence"])
    j.located, j.total, j.method, j.model, j.cost_usd, j.status = res["located"], res["total"], method, model, round(cost, 5), "auto"
    j.updated_at = now()
    db.flush()
    db.add(EngagementHistory(judgment_id=j.id, actor=("llm:" + model) if method == "llm" else "rules", action=action,
                             before=json.dumps(before), after=json.dumps(_snap(j))))
    return action


def override(db: Session, project: Project, schema: EngagementSchema, thinker_id: int, person_id: int,
             cited_work_id: int | None, depth: str | None, relations: list[dict] | None, rationale: str | None,
             summary: str | None = None) -> EngagementJudgment:
    """A human decision: it sets status human, so re-runs leave it alone."""
    keys = {d["key"] for d in schema.depth_list()} | {NA}
    if depth is not None and depth not in keys:
        raise ValueError(f"depth must be one of: {', '.join(sorted(keys))}")
    rel_keys = {r["key"] for r in schema.relation_list()}
    if relations is not None:
        for r in relations:
            if r.get("label") not in rel_keys:
                raise ValueError(f"unknown relation label: {r.get('label')}")
    j = find_judgment(db, project.id, schema.id, thinker_id, person_id, cited_work_id)
    before = _snap(j) if j else {}
    if j is None:
        n = db.scalar(select(func.count()).select_from(CitationEvent).join(Work, Work.id == CitationEvent.work_id).where(
            Work.thinker_id == thinker_id, CitationEvent.person_id == person_id, CitationEvent.status != "rejected",
            *( [CitationEvent.cited_work_id == cited_work_id] if cited_work_id else [])))
        j = EngagementJudgment(project_id=project.id, schema_id=schema.id, thinker_id=thinker_id, person_id=person_id,
                               cited_work_id=cited_work_id, total=n or 0, located=0, depth=NA)
        db.add(j)
    if depth is not None:
        j.depth = depth
    if relations is not None:
        j.relations = json.dumps([{"label": r["label"], "event_ids": [int(x) for x in r.get("event_ids", [])]} for r in relations])
    if rationale is not None:
        j.rationale = rationale.strip()[:4000]
    if summary is not None:
        j.summary = summary.strip()[:400]
    j.status, j.method, j.model, j.cost_usd, j.updated_at = "human", "human", "", 0.0, now()
    db.flush()
    db.add(EngagementHistory(judgment_id=j.id, actor="human", action="override", before=json.dumps(before),
                             after=json.dumps(_snap(j))))
    return j


# ---------------------------------------------------------------- LLM path

SYSTEM_A = ("You are a careful research assistant helping a scholar judge how deeply one author engages another author "
            "in their published texts. Judge only from the passages given. Answer with JSON only.")
SYSTEM_B = ("You are a careful research assistant writing short, plain, accurate justifications of engagement judgments "
            "for a scholar. Cite the passages by their ids. Answer with JSON only.")


def _fmt_passages(ps: list[Passage]) -> str:
    return "\n".join(f"[E{p.event_id}] ({p.title}, {p.year}, p. {p.page}, {p.location}, {p.form}) {p.text[:600]}" for p in ps)


def pick_passages(ps: list[Passage], relations: list[dict], k: int = MAX_PASSAGES) -> list[Passage]:
    ranked = sorted(ps, key=lambda p: (-len(rules.find_cues(p.text, relations)), p.location == "reference_list", -len(p.snippet or "")))
    return sorted(ranked[:k], key=lambda p: (p.year or 0, p.work_id, p.page))


def _works_block(ps: list[Passage], cited: dict[int, CitedWork]) -> list[tuple[int, str, list[Passage]]]:
    by = defaultdict(list)
    for p in ps:
        if p.cited_work_id:
            by[p.cited_work_id].append(p)
    top = sorted(by.items(), key=lambda kv: -len(kv[1]))[:MAX_WORKS]
    return [(cid, cited[cid].title or f"Untitled work ({cited[cid].year})", lst) for cid, lst in top if cid in cited]


def prompt_a(sn: str, person: str, shown: list[Passage], works: list, schema: EngagementSchema) -> str:
    levels = "\n".join(f"- {d['key']}: {d['label']}" for d in rules.depth_levels(schema.depth_list()))
    rels = "\n".join(f"- {r['key']}: {r['label']}" for r in schema.relation_list())
    wl = "\n".join(f"- work {cid}: {title} (passages {', '.join('E%d' % p.event_id for p in lst)})" for cid, title, lst in works)
    return (f"{sn} cites {person}. Passages from {sn}'s texts (each with an id):\n{_fmt_passages(shown)}\n\n"
            f"Depth scale (deepest first):\n{levels}\n\nRelation labels (choose all that apply):\n{rels}\n\n"
            + (f"Cited works to judge separately:\n{wl}\n\n" if wl else "")
            + 'Return JSON: {"depth": "<depth key>", "relations": [{"label": "<relation key>", "event_ids": [<ids as numbers>]}], '
              '"works": [{"id": <work id>, "depth": "<depth key>"}]}. "works" may be empty.')


def prompt_b(sn: str, person: str, shown: list[Passage], depth_lbl: str, rel_lbls: list[str], works: list) -> str:
    wl = "\n".join(f"- work {cid}: {title}" for cid, title, _ in works)
    return (f"{sn} cites {person}. Judged depth of engagement: {depth_lbl}. Relations: {', '.join(rel_lbls) or 'cites'}.\n"
            f"Passages:\n{_fmt_passages(shown)}\n\n" + (f"Cited works:\n{wl}\n\n" if wl else "")
            + 'Write a rationale (2-3 sentences, citing passage ids like E12) and a one-line summary (under 15 words). '
              'Return JSON: {"rationale": "...", "summary": "...", "works": [{"id": <work id>, "rationale": "...", "summary": "..."}]}.')


def _num_ids(v: Any, allowed: set[int]) -> list[int]:
    out = []
    for x in v or []:
        try:
            n = int(str(x).lstrip("E"))
        except ValueError:
            continue
        if n in allowed and n not in out:
            out.append(n)
    return out


def llm_judge(db: Session, budget: ai.Budget | None, schema: EngagementSchema, sn: str, person: Person,
              ps: list[Passage], cited: dict[int, CitedWork], base: dict, base_works: dict[int, dict],
              total_texts: int) -> tuple[dict, dict[int, dict], dict]:
    """AI judgment for one person: `base` and `base_works` (rule-based) are the fallbacks and fill any gap."""
    depths, rels = schema.depth_list(), schema.relation_list()
    shown = pick_passages(ps, rels)
    allowed = {p.event_id for p in shown}
    works = _works_block(ps, cited)
    meta = {"cost": 0.0, "method": "heuristic", "model": "", "note": ""}
    out, out_works = dict(base), {k: dict(v) for k, v in base_works.items()}
    a = ai.run(db, "engagement.classify", SYSTEM_A, prompt_a(sn, person.name, shown, works, schema), bulk=True, as_json=True,
               fallback=lambda: {}, budget=budget, max_tokens=900)
    meta["cost"] += a.cost_usd
    meta["note"] = a.note
    if a.method != "llm" or not isinstance(a.data, dict):
        return out, out_works, meta
    meta["method"], meta["model"] = "llm", a.model or ""
    keys = {d["key"] for d in rules.depth_levels(depths)}
    rel_keys = {r["key"] for r in rels}
    d = a.data
    if d.get("depth") in keys:
        out["depth"] = d["depth"]
    got = []
    for r in d.get("relations") or []:
        if isinstance(r, dict) and r.get("label") in rel_keys:
            ids = _num_ids(r.get("event_ids"), allowed) or [p.event_id for p in shown][:1]
            got.append({"label": r["label"], "event_ids": ids})
    if got:
        out["relations"] = got
    out["evidence"] = [p.event_id for p in shown[:6]]
    out["located"] = len(shown)
    for w in d.get("works") or []:
        if isinstance(w, dict) and w.get("id") in out_works and w.get("depth") in keys:
            out_works[w["id"]].update(depth=w["depth"], llm=True)
    lbl = {x["key"]: x["label"] for x in depths}
    rl = {r["key"]: r["label"] for r in rels}
    try:
        b = ai.run(db, "engagement.rationale", SYSTEM_B,
                   prompt_b(sn, person.name, shown, lbl.get(out["depth"], out["depth"]), [rl.get(r["label"], r["label"]) for r in out["relations"]], works),
                   bulk=False, as_json=True, fallback=lambda: {}, budget=budget, max_tokens=900)
        meta["cost"] += b.cost_usd
        if b.method == "llm" and isinstance(b.data, dict):
            if b.data.get("rationale"):
                out["rationale"] = str(b.data["rationale"])[:4000]
            if b.data.get("summary"):
                out["summary"] = str(b.data["summary"])[:400]
            for w in b.data.get("works") or []:
                if isinstance(w, dict) and w.get("id") in out_works:
                    if w.get("rationale"):
                        out_works[w["id"]].update(rationale=str(w["rationale"])[:2000], llm=True)
                    if w.get("summary"):
                        out_works[w["id"]]["summary"] = str(w["summary"])[:400]
    except ai.BudgetExceeded:
        meta["note"] = "spending cap reached before the written rationale; kept the rule-based one"
        meta["capped"] = True
    return out, out_works, meta


# ---------------------------------------------------------------- the run

def run_thinker(db: Session, project: Project, thinker: Thinker, *, use_llm: bool = False, cap_usd: float = 5.0,
                dry_run: bool = False, top: int = 40, min_events: int = 1, only_missing: bool = False) -> dict:
    schema = ensure_schemas(db, project.id)
    depths, rels = schema.depth_list(), schema.relation_list()
    sn = thinker_surname(thinker)
    texts = db.scalar(select(func.count()).select_from(Work).where(Work.thinker_id == thinker.id)) or 0
    by_person = passages_for(db, thinker)
    order = sorted((pid for pid, ps in by_person.items() if len(ps) >= min_events), key=lambda pid: -len(by_person[pid]))
    persons = {p.id: p for p in db.scalars(select(Person).where(Person.id.in_(order)))} if order else {}
    cited = {c.id: c for c in db.scalars(select(CitedWork).where(CitedWork.id.in_(
        {p.cited_work_id for ps in by_person.values() for p in ps if p.cited_work_id} or {0})))}
    done = {(j.person_id, j.cited_work_id): j for j in db.scalars(select(EngagementJudgment).where(
        EngagementJudgment.project_id == project.id, EngagementJudgment.schema_id == schema.id,
        EngagementJudgment.thinker_id == thinker.id))}
    todo = [pid for pid in order if not (only_missing and (pid, None) in done)]
    ai_on = use_llm and ai.available()
    llm_ids = set(todo[:max(0, top)]) if ai_on else set()
    prov = ai.status()
    if dry_run:
        est = 0.0
        for pid in llm_ids:
            ps = by_person[pid]
            shown = pick_passages(ps, rels)
            works = _works_block(ps, cited)
            est += ai.estimate(SYSTEM_A + prompt_a(sn, persons[pid].name, shown, works, schema), 900, True)
            est += ai.estimate(SYSTEM_B + prompt_b(sn, persons[pid].name, shown, "x", ["x"], works), 900, False)
        return {"dry_run": True, "persons": len(todo), "rule_based": len(todo) - len(llm_ids), "llm_persons": len(llm_ids),
                "estimate_usd": round(est, 4), "cap_usd": cap_usd, "ai_available": ai.available(), "provider": prov,
                "human_kept": sum(1 for pid in todo if (pid, None) in done and done[(pid, None)].status == "human"),
                "note": ("" if ai_on or not use_llm else "No AI provider is configured: everything will be rule-based.")}
    budget = ai.Budget(cap_usd=cap_usd) if ai_on else None
    stats = Counter()
    last_meta = {"method": "heuristic", "provider": "none", "model": None, "cost_usd": 0.0, "note": "rule-based"}
    capped = False
    for pid in todo:
        ps, person = by_person[pid], persons[pid]
        base = rules.classify(sn, rules.natural(person.name), ps, depths, rels, texts)
        by_cw: dict[int, list[Passage]] = defaultdict(list)
        for p in ps:
            if p.cited_work_id:
                by_cw[p.cited_work_id].append(p)
        base_works = {cid: rules.classify(sn, f"{cited[cid].title or 'this work'}", lst, depths, rels, texts)
                      for cid, lst in by_cw.items() if cid in cited}
        method, model, cost = "rules", "", 0.0
        if pid in llm_ids and not capped:
            try:
                base, base_works, meta = llm_judge(db, budget, schema, sn, person, ps, cited, base, base_works, texts)
                cost = meta["cost"]
                if meta.get("capped"):
                    capped = True
                if meta["method"] == "llm":
                    method, model = "llm", meta["model"]
                    last_meta = {"method": "llm", "provider": prov["provider"], "model": meta["model"],
                                 "cost_usd": budget.spent_usd if budget else cost, "note": meta["note"]}
            except ai.BudgetExceeded as e:
                capped = True
                last_meta["note"] = str(e)
        stats[store_auto(db, project, schema, thinker.id, pid, None, base, method, model, cost)] += 1
        for cid, r in base_works.items():
            by_ai = bool(r.get("llm"))
            stats["w_" + store_auto(db, project, schema, thinker.id, pid, cid, r, "llm" if by_ai else "rules", model if by_ai else "")] += 1
        stats["llm" if method == "llm" else "rules"] += 1
    db.commit()
    if not ai_on and use_llm:
        last_meta["note"] = "no AI provider is configured; judged by rules (free)"
    elif not use_llm:
        last_meta["note"] = "rule-based (AI not requested)"
    if capped:
        last_meta["note"] = ((last_meta["note"] if "cap" not in last_meta["note"] else "") + " · spending cap reached; the rest were judged by rules").strip(" ·")
    last_meta["cost_usd"] = round(budget.spent_usd, 5) if budget else 0.0
    return {"dry_run": False, "judged": stats["llm"] + stats["rules"], "by_llm": stats["llm"], "by_rules": stats["rules"],
            "human_kept": stats["kept_human"], "cost_usd": last_meta["cost_usd"], "capped": capped, "ai": last_meta}


def reclassify_one(db: Session, project: Project, schema: EngagementSchema, thinker: Thinker, person_id: int,
                   cited_work_id: int | None) -> EngagementJudgment | None:
    """Rule-based judgment for a single person or work (used when a human override is reverted)."""
    ps = passages_for(db, thinker, [person_id]).get(person_id, [])
    if cited_work_id:
        ps = [p for p in ps if p.cited_work_id == cited_work_id]
    if not ps:
        return None
    person = db.get(Person, person_id)
    texts = db.scalar(select(func.count()).select_from(Work).where(Work.thinker_id == thinker.id)) or 0
    res = rules.classify(thinker_surname(thinker), rules.natural(person.name), ps, schema.depth_list(), schema.relation_list(), texts)
    store_auto(db, project, schema, thinker.id, person_id, cited_work_id, res, "rules")
    return find_judgment(db, project.id, schema.id, thinker.id, person_id, cited_work_id)


# ---------------------------------------------------------------- reading judgments back

def judgments(db: Session, project_id: int, schema_id: int, thinker_id: int) -> list[EngagementJudgment]:
    return list(db.scalars(select(EngagementJudgment).where(
        EngagementJudgment.project_id == project_id, EngagementJudgment.schema_id == schema_id,
        EngagementJudgment.thinker_id == thinker_id)))


def event_counts(db: Session, thinker: Thinker) -> dict[int, tuple[int, int]]:
    """person id -> (events, texts) for the thinker, excluding self-citations and rejected events."""
    rows = db.execute(select(CitationEvent.person_id, func.count(), func.count(func.distinct(CitationEvent.work_id)))
                      .join(Work, Work.id == CitationEvent.work_id)
                      .where(Work.thinker_id == thinker.id, CitationEvent.status != "rejected",
                             CitationEvent.person_id.is_not(None), CitationEvent.person_id != thinker.person_id)
                      .group_by(CitationEvent.person_id))
    return {pid: (n, t) for pid, n, t in rows}


def j_out(j: EngagementJudgment, depths: list[dict], rel_labels: dict[str, str]) -> dict:
    rels = j.relation_list()
    return {"id": j.id, "person_id": j.person_id, "cited_work_id": j.cited_work_id, "depth": j.depth,
            "depth_label": depth_label(depths, j.depth), "relations": [{"label": r["label"], "name": rel_labels.get(r["label"], r["label"]),
                                                                          "event_ids": r.get("event_ids", [])} for r in rels],
            "rationale": j.rationale, "summary": j.summary, "evidence": j.evidence_ids(),
            "coverage": {"located": j.located, "total": j.total}, "method": j.method, "model": j.model,
            "cost_usd": j.cost_usd, "status": j.status, "updated_at": j.updated_at.isoformat() if j.updated_at else None}


def person_depths(db: Session, project_id: int, thinker_id: int) -> dict[int, str]:
    """Deepest engagement per cited person for a thinker (a human person-level decision wins). Used by Compare."""
    schema = ensure_schemas(db, project_id)
    return {pid: v["depth"] for pid, v in person_map(db, schema, project_id, thinker_id).items()}


def person_map(db: Session, schema: EngagementSchema, project_id: int, thinker_id: int,
               counts: dict | None = None) -> dict[int, dict]:
    depths = schema.depth_list() + [rules.NA_DEPTH]
    rel_labels = {r["key"]: r["label"] for r in schema.relation_list()}
    best: dict[int, dict] = {}
    by_person: dict[int, list[EngagementJudgment]] = defaultdict(list)
    for j in judgments(db, project_id, schema.id, thinker_id):
        by_person[j.person_id].append(j)
    for pid, js in by_person.items():
        top = next((j for j in js if j.cited_work_id is None), None)
        w = lambda j: rules.depth_weight(depths, j.depth)  # noqa: E731
        deepest = top if top is not None and top.status == "human" else max(js, key=w)
        rel_counts: Counter = Counter()
        if top is not None:
            for r in top.relation_list():
                rel_counts[r["label"]] += max(1, len(r.get("event_ids", [])))
        n = counts.get(pid, (0, 0))[0] if counts else 0
        best[pid] = {"depth": deepest.depth, "depth_label": depth_label(depths, deepest.depth), "weight": w(deepest),
                     "rationale": (top or deepest).rationale, "summary": (top or deepest).summary,
                     "relations": {rel_labels.get(k, k): v for k, v in rel_counts.items()},
                     "relation_keys": dict(rel_counts), "status": (top or deepest).status, "method": (top or deepest).method,
                     "model": (top or deepest).model, "importance": round(w(deepest) * n, 3)}
    return best


def overview(db: Session, project: Project, thinker: Thinker) -> dict:
    schema = ensure_schemas(db, project.id)
    depths = schema.depth_list() + [rules.NA_DEPTH]
    rel_labels = {r["key"]: r["label"] for r in schema.relation_list()}
    js = judgments(db, project.id, schema.id, thinker.id)
    rows = db.execute(select(CitationEvent.person_id, CitationEvent.cited_work_id, func.count(),
                             func.count(func.distinct(CitationEvent.work_id)))
                      .join(Work, Work.id == CitationEvent.work_id)
                      .where(Work.thinker_id == thinker.id, CitationEvent.status != "rejected",
                             CitationEvent.person_id.is_not(None), CitationEvent.person_id != thinker.person_id)
                      .group_by(CitationEvent.person_id, CitationEvent.cited_work_id)).all()
    works = {(p, c): (n, t) for p, c, n, t in rows if c}
    persons = {p for p, _, _, _ in rows}
    wj = {j.cited_work_id: j for j in js if j.cited_work_id}
    pj = {j.person_id: j for j in js if j.cited_work_id is None}
    w_assessed = [c for (_, c) in works if c in wj and wj[c].depth != NA]
    dist = Counter(wj[c].depth for c in w_assessed)
    levels = [d["key"] for d in depths if d["key"] != NA]
    na_w = len(works) - len(w_assessed)
    top_key = levels[0] if levels else None
    cw = {c.id: c for c in db.scalars(select(CitedWork).where(CitedWork.id.in_([c for c in wj])))} if wj else {}
    pn = {p.id: p.name for p in db.scalars(select(Person).where(Person.id.in_(persons)))} if persons else {}
    wkey = {c: (p, c) for (p, c) in works}
    top = sorted((c for c in w_assessed if wj[c].depth == top_key), key=lambda c: -works[wkey[c]][0])[:8]
    top_out = []
    for c in top:
        k = wkey[c]
        top_out.append({"cited_work_id": c, "title": cw[c].title if c in cw else "", "year": cw[c].year if c in cw else None,
                        "person_id": k[0], "person": pn.get(k[0], "?"), "events": works[k][0], "texts": works[k][1],
                        "summary": wj[c].summary, "status": wj[c].status})
    methods = Counter(j.method for j in js)
    last = max((j.updated_at for j in js), default=None)
    return {
        "thinker": {"id": thinker.id, "name": thinker.name},
        "schema": schema_out(schema),
        "works": {"total": len(works), "assessed": len(w_assessed)},
        "persons": {"total": len(persons), "assessed": sum(1 for p in persons if p in pj and pj[p].depth != NA)},
        "distribution": [{"key": d["key"], "label": d["label"], "works": (dist.get(d["key"], 0) if d["key"] != NA else na_w)} for d in depths],
        "top_central": top_out, "top_depth": depth_label(depths, top_key) if top_key else "",
        "methods": dict(methods), "human": sum(1 for j in js if j.status == "human"),
        "relation_totals": {rel_labels.get(k, k): v for k, v in Counter(
            r["label"] for j in js if j.cited_work_id is None for r in j.relation_list()).items()},
        "last_run": last.isoformat() if last else None,
        "caveat": "Judgments describe the prepared corpus: the texts held for this thinker. Filters change which citations are "
                  "shown, not the judgments. Automatic judgments are AI or rule-based and can be overridden; human decisions are kept on re-runs.",
    }


def table(db: Session, project: Project, thinker: Thinker, depth: str | None = None, q: str | None = None, limit: int = 500) -> dict:
    schema = ensure_schemas(db, project.id)
    depths = schema.depth_list() + [rules.NA_DEPTH]
    rel_labels = {r["key"]: r["label"] for r in schema.relation_list()}
    counts = event_counts(db, thinker)
    js = judgments(db, project.id, schema.id, thinker.id)
    pj = {j.person_id: j for j in js if j.cited_work_id is None}
    wcount = Counter(j.person_id for j in js if j.cited_work_id)
    wdone = Counter(j.person_id for j in js if j.cited_work_id and j.depth != NA)
    pmap = person_map(db, schema, project.id, thinker.id, counts)
    names = {p.id: p.name for p in db.scalars(select(Person).where(Person.id.in_(list(counts))))} if counts else {}
    held = {t.person_id for t in db.scalars(select(Thinker).where(Thinker.id.in_(thinker_ids(db, project.id))))}
    rows = []
    for pid, (n, t) in counts.items():
        name = names.get(pid, "?")
        if q and q.lower() not in name.lower():
            continue
        m = pmap.get(pid)
        d = m["depth"] if m else NA
        if depth and d != depth:
            continue
        j = pj.get(pid)
        rows.append({"person_id": pid, "name": name, "events": n, "texts": t, "depth": d, "depth_label": depth_label(depths, d),
                     "importance": m["importance"] if m else 0.0, "relations": [{"name": k, "count": v} for k, v in (m["relations"].items() if m else [])],
                     "summary": m["summary"] if m else "", "rationale": m["rationale"] if m else "", "status": m["status"] if m else None,
                     "method": m["method"] if m else None, "model": m["model"] if m else "", "judgment": j_out(j, depths, rel_labels) if j else None,
                     "works_judged": wdone.get(pid, 0), "works_total": wcount.get(pid, 0), "held": pid in held})
    rows.sort(key=lambda r: (-r["importance"], -r["events"], r["name"]))
    return {"schema": schema_out(schema), "total": len(rows), "rows": rows[:limit]}


def people(db: Session, project: Project, thinker: Thinker) -> dict:
    """Per-person map used to colour the universe chart and fill the People table."""
    schema = ensure_schemas(db, project.id)
    counts = event_counts(db, thinker)
    pmap = person_map(db, schema, project.id, thinker.id, counts)
    return {"schema": schema_out(schema), "assessed": len(pmap), "people": {str(k): v for k, v in pmap.items()}}


def person_detail(db: Session, project: Project, thinker: Thinker, person_id: int) -> dict:
    schema = ensure_schemas(db, project.id)
    depths = schema.depth_list() + [rules.NA_DEPTH]
    rel_labels = {r["key"]: r["label"] for r in schema.relation_list()}
    person = db.get(Person, person_id)
    ps = passages_for(db, thinker, [person_id]).get(person_id, [])
    js = [j for j in judgments(db, project.id, schema.id, thinker.id) if j.person_id == person_id]
    pj = next((j for j in js if j.cited_work_id is None), None)
    wj = {j.cited_work_id: j for j in js if j.cited_work_id}
    pidx = {p.event_id: p for p in ps}
    printed = printed_pages(db, list({(p.work_id, p.page) for p in ps}))
    cw = {c.id: c for c in db.scalars(select(CitedWork).where(CitedWork.person_id == person_id))}
    by_cw: dict[int, list[Passage]] = defaultdict(list)
    for p in ps:
        if p.cited_work_id:
            by_cw[p.cited_work_id].append(p)

    def block(j: EngagementJudgment | None, lst: list[Passage]) -> dict:
        out = j_out(j, depths, rel_labels) if j else None
        ev = [pidx[i] for i in (j.evidence_ids() if j else []) if i in pidx]
        return {"judgment": out, "passages": [passage_out(p, printed) for p in ev]}

    works = []
    for cid, lst in by_cw.items():
        j = wj.get(cid)
        c = cw.get(cid)
        d = j.depth if j else NA
        works.append({"cited_work_id": cid, "title": (c.title if c else "") or f"Untitled work ({c.year if c else '?'})",
                      "year": c.year if c else None, "events": len(lst), "texts": len({p.work_id for p in lst}),
                      "depth": d, "depth_label": depth_label(depths, d), "weight": rules.depth_weight(depths, d),
                      "importance": round(rules.depth_weight(depths, d) * len(lst), 3), **block(j, lst)})
    works.sort(key=lambda w: (-w["importance"], -w["events"], w["title"]))
    pmap = person_map(db, schema, project.id, thinker.id, {person_id: (len(ps), 0)})
    m = pmap.get(person_id)
    unatt = [p for p in ps if not p.cited_work_id]
    return {"thinker": {"id": thinker.id, "name": thinker.name}, "person": {"id": person_id, "name": person.name if person else "?"},
            "schema": schema_out(schema), "events": len(ps),
            "depth": m["depth"] if m else NA, "depth_label": m["depth_label"] if m else "Not assessed",
            "person_judgment": block(pj, ps), "works": works, "unattributed_events": len(unatt)}


# ---------------------------------------------------------------- cited back, explain

def cited_back(db: Session, project: Project, thinker: Thinker, person_id: int) -> dict:
    """Does the cited person (if they are a thinker held in this project) cite this thinker back?"""
    sn = thinker_surname(thinker)
    other = db.scalar(select(Thinker).where(Thinker.person_id == person_id, Thinker.id != thinker.id,
                                            Thinker.id.in_(thinker_ids(db, project.id))))
    base = {"thinker": {"id": thinker.id, "name": thinker.name}, "held": other is not None}
    if other is None:
        return {**base, "cited_back": None, "events": 0, "texts": 0, "examples": [],
                "text": "This person is not a thinker whose texts are held in this project, so a citation back cannot be checked."}
    rows = db.execute(select(CitationEvent, Work).join(Work, Work.id == CitationEvent.work_id).where(
        Work.thinker_id == other.id, CitationEvent.person_id == thinker.person_id,
        CitationEvent.status != "rejected").order_by(Work.year, CitationEvent.page)).all()
    printed = printed_pages(db, list({(w.id, e.page) for e, w in rows}))
    ex = [{"event_id": e.id, "work_id": w.id, "work_title": w.title, "year": w.year, "page": e.page,
           "printed_page": printed.get((w.id, e.page)), "snippet": e.snippet} for e, w in rows[:5]]
    texts = len({w.id for _, w in rows})
    on = other.name.split(",")[0]
    text = (f"{on} cites {sn} back: {len(rows)} event{'s' if len(rows) != 1 else ''} in {texts} text{'s' if texts != 1 else ''}."
            if rows else f"{on} is held in this project, but none of their texts cite {sn}.")
    return {**base, "other": {"id": other.id, "name": other.name}, "cited_back": bool(rows), "events": len(rows),
            "texts": texts, "examples": ex, "text": text}


SYSTEM_EXPLAIN = ("You explain to a scholar, in one short plain paragraph, what a single citation is doing in its text: "
                  "how the cited author is used (builds on, criticizes, evidence, comparison, passing mention...). "
                  "Use only the passage. No JSON.")


def explain(db: Session, project: Project, event_id: int, use_ai: bool = False) -> dict:
    e = db.get(CitationEvent, event_id)
    w = db.get(Work, e.work_id) if e else None
    if not e or not w or w.thinker_id not in thinker_ids(db, project.id) or e.person_id is None:
        from fastapi import HTTPException
        raise HTTPException(404, "citation event not found in this project")
    thinker = db.get(Thinker, w.thinker_id)
    person = db.get(Person, e.person_id)
    schema = ensure_schemas(db, project.id)
    printed = printed_pages(db, [(w.id, e.page)]).get((w.id, e.page))
    p = Passage(e.id, w.id, w.year, e.page, printed, e.location, e.form, e.snippet or "", e.note_text, e.cited_work_id, w.title)
    same_text = db.scalar(select(func.count()).select_from(CitationEvent).where(
        CitationEvent.work_id == w.id, CitationEvent.person_id == e.person_id, CitationEvent.status != "rejected")) or 1
    total = db.scalar(select(func.count()).select_from(CitationEvent).join(Work, Work.id == CitationEvent.work_id).where(
        Work.thinker_id == thinker.id, CitationEvent.person_id == e.person_id, CitationEvent.status != "rejected")) or 1
    sn = thinker_surname(thinker)
    rule_text = rules.explain_event(sn, rules.natural(person.name), p, same_text, total, schema.relation_list())
    prompt = (f"{sn} cites {person.name} in \"{w.title}\" ({w.year}), p. {printed or e.page}, {e.location}, {e.form}.\n"
              f"Passage: {e.snippet}\nNote: {e.note_text or '(none)'}\nExplain this citation in 2-3 sentences.")
    res = ai.run(db, "engagement.explain", SYSTEM_EXPLAIN, prompt, bulk=False, fallback=lambda: rule_text,
                 use_llm=use_ai, max_tokens=400, work_id=w.id)
    db.commit()
    return {"event_id": e.id, "paragraph": str(res.text or res.data), "ai": res.as_dict()}
