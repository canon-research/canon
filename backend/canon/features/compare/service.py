"""N-way comparison of thinkers: who they both cite, how much, how deeply, and how differently."""
from __future__ import annotations

import itertools
import math
from collections import Counter, defaultdict
from typing import Iterable

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ... import embed
from ...models import CitedWork, ExternalId, Person, Thinker, Work
from ..engagement import rules as eng_rules
from ..engagement import service as eng
from ..engagement.query import event_rows
from ..projects import Project, thinker_ids

MAX_THINKERS = 6
MAX_ROWS = 400
MAX_CONTEXTS = 40


class Side:
    """What one thinker cites under the current filters."""

    def __init__(self, thinker: Thinker, rows, min_events: int):
        self.thinker = thinker
        self.rows = rows
        self.self_events = 0
        raw: dict[int, dict] = defaultdict(lambda: {"events": 0, "texts": set(), "works": set(), "years": []})
        self.cites_person: dict[int, dict] = defaultdict(lambda: {"events": 0, "texts": set()})  # to later find mutual citation
        for e, w in rows:
            if e.person_id == thinker.person_id:
                self.self_events += 1
                continue
            d = raw[e.person_id]
            d["events"] += 1
            d["texts"].add(w.id)
            if e.cited_work_id:
                d["works"].add(e.cited_work_id)
            if w.year:
                d["years"].append(w.year)
            self.cites_person[e.person_id]["events"] += 1
            self.cites_person[e.person_id]["texts"].add(w.id)
        self.persons = {p: d for p, d in raw.items() if d["events"] >= min_events}
        self.works = {c for d in self.persons.values() for c in d["works"]}
        self.events = sum(d["events"] for d in self.persons.values())


def jaccard(a: set, b: set) -> float:
    u = len(a | b)
    return round(len(a & b) / u, 4) if u else 0.0


def parse_ids(raw: str) -> list[int]:
    ids = []
    for x in (raw or "").split(","):
        if x.strip().isdigit() and int(x) not in ids:
            ids.append(int(x))
    return ids


def load_thinkers(db: Session, project: Project, raw: str) -> list[Thinker]:
    from fastapi import HTTPException

    ids = parse_ids(raw)
    if not 2 <= len(ids) <= MAX_THINKERS:
        raise HTTPException(400, f"compare between 2 and {MAX_THINKERS} thinkers (thinkers=1,2,...)")
    ok = set(thinker_ids(db, project.id))
    out = []
    for i in ids:
        t = db.get(Thinker, i)
        if not t or i not in ok:
            raise HTTPException(404, f"thinker {i} is not in this project")
        out.append(t)
    return out


def _known(db: Session, pids: Iterable[int]) -> set[int]:
    pids = list(pids)
    if not pids:
        return set()
    linked = set(db.scalars(select(ExternalId.entity_id).where(ExternalId.entity == "person", ExternalId.entity_id.in_(pids))))
    held = set(db.scalars(select(Thinker.person_id).where(Thinker.person_id.in_(pids))))
    return linked | held


def compare(db: Session, project: Project, thinkers: list[Thinker], f) -> dict:
    f.self_cites = True  # the self-citation exclusion is done here, so that it can be reported
    sides = [Side(t, event_rows(db, t, f), f.min_events) for t in thinkers]
    n = len(sides)
    depths_by = {s.thinker.id: eng.person_depths(db, project.id, s.thinker.id) for s in sides}
    schema = eng.ensure_schemas(db, project.id)
    dlist = schema.depth_list() + [eng_rules.NA_DEPTH]
    own = {s.thinker.person_id for s in sides}
    sets = [set(s.persons) - own for s in sides]
    shared = set.intersection(*sets) if sets else set()
    union = set.union(*sets) if sets else set()
    held = set(db.scalars(select(Thinker.person_id).where(Thinker.id.in_(thinker_ids(db, project.id)))))
    known = _known(db, union | own)
    names = {p.id: p.name for p in db.scalars(select(Person).where(Person.id.in_(union)))} if union else {}

    def depth_of(i: int, pid: int) -> dict:
        k = depths_by[sides[i].thinker.id].get(pid, eng_rules.NA)
        return {"depth": k, "depth_label": eng.depth_label(dlist, k), "weight": eng_rules.depth_weight(dlist, k)}

    def per_thinker(pid: int) -> list[dict]:
        out = []
        for i, s in enumerate(sides):
            d = s.persons.get(pid)
            out.append({"thinker_id": s.thinker.id, "events": d["events"] if d else 0, "texts": len(d["texts"]) if d else 0,
                        "first_year": min(d["years"]) if d and d["years"] else None,
                        "last_year": max(d["years"]) if d and d["years"] else None, **depth_of(i, pid)})
        return out

    shared_rows = []
    for pid in shared:
        pt = per_thinker(pid)
        ev = [x["events"] for x in pt]
        row = {"person_id": pid, "name": names.get(pid, "?"), "per_thinker": pt, "min": min(ev), "sum": sum(ev),
               "held": pid in held, "known": pid in known}
        if n == 2:
            row["log_ratio"] = round(math.log10(ev[0] / ev[1]), 4)
        shared_rows.append(row)
    shared_rows.sort(key=lambda r: (-r["min"], -r["sum"], r["name"]))

    only = []
    for i, s in enumerate(sides):
        mine = sets[i] - set.union(*(sets[j] for j in range(n) if j != i)) if n > 1 else sets[i]
        rows = []
        for pid in mine:
            d = s.persons[pid]
            dp = depth_of(i, pid)
            rows.append({"person_id": pid, "name": names.get(pid, "?"), "events": d["events"], "texts": len(d["texts"]),
                         "held": pid in held, "known": pid in known, **dp})
        rows.sort(key=lambda r: (-r["weight"], -r["events"], r["name"]))
        only.append({"thinker_id": s.thinker.id, "total": len(rows), "persons": rows[:MAX_ROWS]})

    # works cited by every compared thinker
    wsets = [s.works for s in sides]
    shared_w = set.intersection(*wsets) if wsets else set()
    cw = {c.id: c for c in db.scalars(select(CitedWork).where(CitedWork.id.in_(shared_w)))} if shared_w else {}
    pn = {p.id: p.name for p in db.scalars(select(Person).where(Person.id.in_({c.person_id for c in cw.values()})))} if cw else {}
    # per-work event counts need the rows again
    wcount = [defaultdict(lambda: [0, set()]) for _ in sides]
    for i, s in enumerate(sides):
        for e, w in s.rows:
            if e.cited_work_id in shared_w and e.person_id in s.persons:
                wcount[i][e.cited_work_id][0] += 1
                wcount[i][e.cited_work_id][1].add(w.id)
    works_rows = []
    for cid in shared_w:
        c = cw.get(cid)
        pt = [{"thinker_id": s.thinker.id, "events": wcount[i][cid][0], "texts": len(wcount[i][cid][1])} for i, s in enumerate(sides)]
        ev = [x["events"] for x in pt]
        works_rows.append({"cited_work_id": cid, "title": (c.title if c else "") or "Untitled work", "year": c.year if c else None,
                           "person_id": c.person_id if c else None, "person": pn.get(c.person_id, "?") if c else "?",
                           "per_thinker": pt, "min": min(ev), "sum": sum(ev)})
    works_rows.sort(key=lambda r: (-r["min"], -r["sum"], r["title"]))

    # mutual citation: A cites B (events, texts in A's texts)
    mutual = []
    for i, a in enumerate(sides):
        for j, b in enumerate(sides):
            if i == j:
                continue
            d = a.cites_person.get(b.thinker.person_id)
            mutual.append({"from": a.thinker.id, "to": b.thinker.id, "events": d["events"] if d else 0,
                           "texts": len(d["texts"]) if d else 0})

    # Venn-style intersections: persons cited by exactly this set of thinkers
    inter = []
    members = defaultdict(list)
    for pid in union:
        members[tuple(i for i in range(n) if pid in sets[i])].append(pid)
    for key, pids in members.items():
        pids.sort(key=lambda p: -sum(sides[i].persons[p]["events"] for i in key))
        inter.append({"members": [sides[i].thinker.id for i in key], "size": len(pids),
                      "examples": [names.get(p, "?") for p in pids[:5]]})
    inter.sort(key=lambda x: (-x["size"], len(x["members"])))

    ids = [s.thinker.id for s in sides]
    pj = [[1.0 if i == j else jaccard(sets[i], sets[j]) for j in range(n)] for i in range(n)]
    wj = [[1.0 if i == j else jaccard(wsets[i], wsets[j]) for j in range(n)] for i in range(n)]
    return {
        "thinkers": [{"id": s.thinker.id, "name": s.thinker.name, "persons": len(sets[i]), "events": s.events,
                      "texts": db.scalar(select(func.count()).where(Work.thinker_id == s.thinker.id)) or 0,
                      "self_events": s.self_events,
                      "assessed": sum(1 for p in sets[i] if depths_by[s.thinker.id].get(p, eng_rules.NA) != eng_rules.NA)}
                     for i, s in enumerate(sides)],
        "ids": ids, "schema": eng.schema_out(schema),
        "totals": {"shared": len(shared), "union": len(union), "shared_works": len(shared_w), "union_works": len(set.union(*wsets)) if wsets else 0},
        "jaccard": {"ids": ids, "persons": pj, "works": wj},
        "self_citations": [{"thinker_id": s.thinker.id, "events": s.self_events} for s in sides],
        "mutual": mutual, "shared": shared_rows[:MAX_ROWS], "only": only, "shared_works": works_rows[:MAX_ROWS],
        "intersections": inter[:40],
        "note": "Judgments of depth come from the project's engagement schema (AI, rule-based or human); persons not yet assessed show as not assessed.",
    }


# ---------------------------------------------------------------- aligned usage

def _event_vectors(db: Session, items: list[tuple[int, str]]) -> dict[int, np.ndarray]:
    if not items:
        return {}
    try:
        out = embed.ensure(db, "event", items)
        db.commit()
        return out
    except Exception:  # a read-only demo database, or the embedding store is busy: compute without saving
        db.rollback()
        vecs = embed.embed_texts([t for _, t in items])
        return {rid: vecs[i] for i, (rid, _) in enumerate(items)}


def _label(score: float, semantic: bool) -> str:
    hi, mid = (0.75, 0.55) if semantic else (0.35, 0.15)
    return "very similar" if score >= hi else "related" if score >= mid else "different"


def usage(db: Session, project: Project, thinkers: list[Thinker], person_id: int, f) -> dict:
    from fastapi import HTTPException

    person = db.get(Person, person_id)
    if not person:
        raise HTTPException(404, "person not found")
    printed_need: set[tuple[int, int]] = set()
    sides = []
    for t in thinkers:
        rows = [(e, w) for e, w in event_rows(db, t, f) if e.person_id == person_id]
        rows.sort(key=lambda r: (r[1].year or 0, r[1].id, r[0].page, r[0].id))
        sides.append((t, rows))
        printed_need |= {(w.id, e.page) for e, w in rows[:MAX_CONTEXTS]}
    printed = eng.printed_pages(db, list(printed_need))
    info = embed.info()
    out_sides, vecs, cents = [], [], []
    for t, rows in sides:
        shown = rows[:MAX_CONTEXTS]
        v = _event_vectors(db, [(e.id, e.snippet or e.raw) for e, _ in shown])
        mat = np.vstack([v[e.id] for e, _ in shown]) if shown else np.zeros((0, embed._HASH.dim), dtype=np.float32)
        vecs.append(mat)
        c = mat.mean(axis=0) if len(mat) else None
        cents.append(c / (np.linalg.norm(c) or 1.0) if c is not None else None)
        out_sides.append({"thinker_id": t.id, "name": t.name, "events": len(rows), "texts": len({w.id for _, w in rows}),
                          "contexts": [{"event_id": e.id, "work_id": w.id, "work_title": w.title, "year": w.year, "page": e.page,
                                        "printed_page": printed.get((w.id, e.page)), "location": e.location, "form": e.form,
                                        "snippet": e.snippet, "note_text": e.note_text} for e, w in shown]})
    n = len(sides)
    pairs = []
    for i, j in itertools.combinations(range(n), 2):
        if cents[i] is None or cents[j] is None or vecs[i].shape[1] != vecs[j].shape[1]:
            pairs.append({"a": sides[i][0].id, "b": sides[j][0].id, "score": None, "label": "no contexts", "most": [], "least": []})
            continue
        score = float(cents[i] @ cents[j])
        m = vecs[i] @ vecs[j].T
        flat = [(float(m[a, b]), a, b) for a in range(m.shape[0]) for b in range(m.shape[1])]
        flat.sort(reverse=True)

        def pick(seq):
            seen_a, seen_b, res = set(), set(), []
            for s, a, b in seq:
                if a in seen_a or b in seen_b:
                    continue
                seen_a.add(a)
                seen_b.add(b)
                res.append({"a_event": out_sides[i]["contexts"][a]["event_id"], "b_event": out_sides[j]["contexts"][b]["event_id"],
                            "score": round(s, 3)})
                if len(res) == 3:
                    break
            return res
        pairs.append({"a": sides[i][0].id, "b": sides[j][0].id, "score": round(score, 3), "label": _label(score, info["semantic"]),
                      "most": pick(flat), "least": pick(reversed(flat))})
    return {"person": {"id": person.id, "name": person.name}, "thinkers": out_sides, "pairs": pairs,
            "embedding": {"model": info["model"], "semantic": info["semantic"],
                          "note": ("Cosine similarity between the average vectors of each thinker's contexts. " +
                                   ("" if info["semantic"] else "Built-in vectors match wording, not meaning; use an embedding model for deeper similarity."))}}
