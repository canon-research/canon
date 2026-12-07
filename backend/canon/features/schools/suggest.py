"""Suggestions for school trees: rule-based by co-citation, optionally refined by an AI judgment. Nothing here edits
a school directly: every change goes through the review queue (`queue.propose`) with an undo."""
from __future__ import annotations

import json
import math
import re
from collections import defaultdict

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ... import ai
from ...models import Person, TextChunk
from ..projects import Project
from ..queue import Proposal, propose, register
from . import core
from .analysis import Corpus
from .models import School, SchoolEdge, SchoolMember


# ---------------------------------------------------------------- queue kinds (apply + undo)

def _person(db: Session, item: dict) -> Person:
    return core.resolve_person(db, item.get("person_id"), item.get("person_name"))


def apply_add_member(db, project_id, payload):
    p = _person(db, payload)
    created = core.add_member(db, project_id, payload["school_id"], p.id, payload.get("circle", "member"), by="ai",
                              source=payload.get("source", ""), note=payload.get("note", ""))
    return {"created": created, "person_id": p.id}


def undo_add_member(db, project_id, payload, info):
    if info.get("created"):
        core.remove_member(db, project_id, payload["school_id"], info["person_id"], by="human")


def apply_remove_member(db, project_id, payload):
    m = core.remove_member(db, project_id, payload["school_id"], payload["person_id"], by="ai")
    return {"removed": bool(m), "circle": m.circle if m else "member", "note": m.note if m else "",
            "source": m.source if m else ""}


def undo_remove_member(db, project_id, payload, info):
    if info.get("removed"):
        core.add_member(db, project_id, payload["school_id"], payload["person_id"], info.get("circle", "member"),
                        by="human", source=info.get("source", ""), note=info.get("note", ""))


def apply_add_edge(db, project_id, payload):
    return {"created": core.add_edge(db, project_id, payload["parent_id"], payload["child_id"], by="ai",
                                     source=payload.get("source", ""))}


def undo_add_edge(db, project_id, payload, info):
    if info.get("created"):
        core.remove_edge(db, project_id, payload["parent_id"], payload["child_id"])


def apply_add_school(db, project_id, payload):
    src = payload.get("source", "")
    existing = db.scalar(select(School).where(School.project_id == project_id, School.name == payload["name"]))
    s = existing or core.create_school(db, project_id, payload["name"], payload.get("description", ""),
                                       payload.get("color"), by="ai", source=src)
    info = {"school_id": s.id, "created": existing is None, "members": [], "edges": []}
    for it in payload.get("members", []):
        p = _person(db, it)
        if core.add_member(db, project_id, s.id, p.id, it.get("circle", "member"), by="ai", source=src, note=it.get("why", "")):
            info["members"].append(p.id)
    for pid in payload.get("parent_ids", []):
        if core.add_edge(db, project_id, pid, s.id, by="ai", source=src):
            info["edges"].append([pid, s.id])
    for cid in payload.get("child_ids", []):
        if core.add_edge(db, project_id, s.id, cid, by="ai", source=src):
            info["edges"].append([s.id, cid])
    return info


def undo_add_school(db, project_id, payload, info):
    sid = info["school_id"]
    if info.get("created"):
        if db.get(School, sid):
            core.delete_school(db, project_id, sid)
        return
    for pid in info.get("members", []):
        core.remove_member(db, project_id, sid, pid)
    for p, c in info.get("edges", []):
        core.remove_edge(db, project_id, p, c)


def _soft(fn):
    """The queue keeps a proposal that raises an HTTPException pending; one that raises anything else is marked failed
    with the message, which is what a refused cycle or a missing person should be."""
    def wrapped(db, project_id, payload):
        try:
            return fn(db, project_id, payload)
        except HTTPException as e:
            raise ValueError(e.detail) from e
    return wrapped


register("schools.add_member", _soft(apply_add_member), undo_add_member, label="Add a member to a school")
register("schools.remove_member", _soft(apply_remove_member), undo_remove_member, label="Remove a member from a school")
register("schools.add_school", _soft(apply_add_school), undo_add_school, label="Add a school")
register("schools.add_edge", _soft(apply_add_edge), undo_add_edge, label="Link two schools in the tree")


# ---------------------------------------------------------------- rule-based: co-citation

def cocitation_candidates(db: Session, project_id: int, seeds: set[int], exclude: set[int] | None = None,
                          limit: int = 12, min_works: int = 2) -> list[dict]:
    """Persons cited in the same texts and on the same pages as the seed persons, scored 0-1.
    score = 0.7 * cosine(texts citing the person, texts citing a seed) + 0.3 * share of the person's pages that also cite a seed."""
    corpus = Corpus(db, project_id)
    works_by: dict[int, set[int]] = defaultdict(set)
    pages_by: dict[int, set[tuple]] = defaultdict(set)
    seed_cites: dict[int, set[int]] = defaultdict(set)  # work -> seed persons cited in it
    for e in corpus.events:
        works_by[e.person_id].add(e.work_id)
        pages_by[e.person_id].add((e.work_id, e.page))
        if e.person_id in seeds:
            seed_cites[e.work_id].add(e.person_id)
    seed_works = set(seed_cites)
    seed_pages = set().union(*[pages_by[p] for p in seeds]) if seeds else set()
    skip = set(seeds) | (exclude or set())
    out = []
    for pid, ws in works_by.items():
        if pid in skip:
            continue
        co = ws & seed_works
        if len(co) < min_works:
            continue
        cos = len(co) / math.sqrt(len(ws) * len(seed_works))
        pco = pages_by[pid] & seed_pages
        score = round(0.7 * cos + 0.3 * len(pco) / len(pages_by[pid]), 3)
        why = [{**corpus.work_info(w), "members": sorted(corpus.name(p) for p in seed_cites[w])}
               for w in sorted(co, key=lambda w: (-len(seed_cites[w]), corpus.works[w].year or 0))]
        out.append({"person_id": pid, "name": corpus.name(pid), "score": score, "texts_co": len(co), "pages_co": len(pco),
                    "texts_citing": len(ws), "why": why[:6], "detail": _why_text(corpus.name(pid), len(co), len(ws), len(pco), why)})
    out.sort(key=lambda r: (-r["score"], r["name"]))
    return out[:limit]


def _why_text(name: str, co: int, total: int, pages: int, why: list[dict]) -> str:
    texts = "; ".join(f"{w['title']} ({w['thinker']}, {w['year']}) cites {', '.join(w['members'][:3])}" for w in why[:4])
    return (f"{name} is cited in {co} of the {total} texts that cite them that also cite members of this school, and on "
            f"{pages} of the same pages. Co-citing texts: {texts}.")


def cluster_members(db: Session, project_id: int, person_ids: list[int], max_clusters: int = 4, threshold: float = 0.2) -> list[list[int]]:
    """Group persons by which held texts cite them (average-linkage on Jaccard similarity). Never fewer than 2 groups."""
    corpus = Corpus(db, project_id, set(person_ids))
    ws: dict[int, set[int]] = defaultdict(set)
    for e in corpus.events:
        ws[e.person_id].add(e.work_id)
    clusters = [[p] for p in person_ids if ws.get(p)]

    def sim(a, b):
        vals = [len(ws[x] & ws[y]) / len(ws[x] | ws[y]) for x in a for y in b]
        return sum(vals) / len(vals)

    while len(clusters) > 2:
        best = max(((sim(clusters[i], clusters[j]), i, j) for i in range(len(clusters)) for j in range(i + 1, len(clusters))))
        if best[0] < threshold and len(clusters) <= max_clusters:
            break
        _, i, j = best
        clusters[i] += clusters.pop(j)
    return [c for c in clusters if len(c) >= 2]


def _event_counts(db: Session, project_id: int, ids) -> dict[int, int]:
    corpus = Corpus(db, project_id, set(ids))
    n: dict[int, int] = defaultdict(int)
    for e in corpus.events:
        n[e.person_id] += 1
    return n


# ---------------------------------------------------------------- shared plumbing

SYSTEM = ("You help a scholar build trees of schools of thought from a corpus of citations. You are given real data: "
          "persons cited in held texts and co-citation statistics. Prefer persons from the data. Answer with JSON only.")


def _label(res) -> str:
    return res.label


def _summary_members(db, project_id, items, circle_default="member") -> list[dict]:
    """Normalise member items from rules or from a model into {person_id|person_name, circle, why}."""
    out, seen, extras = [], set(), 0
    for it in items or []:
        circle = it.get("circle") if it.get("circle") in ("founder", "member", "associate") else circle_default
        if it.get("person_id"):
            pid = it["person_id"]
        else:
            p = core.find_person(db, it.get("name", ""))
            pid = p.id if p else None
        key = pid or (it.get("name") or "").lower()
        if not key or key in seen:
            continue
        if pid is None:
            extras += 1
            if extras > 5:
                continue
        seen.add(key)
        d = {"circle": circle, "why": str(it.get("why") or it.get("detail") or "")[:400]}
        if pid:
            d["person_id"] = pid
        else:
            d["person_name"] = it["name"]
        out.append(d)
    return out


def _person_name(db, item) -> str:
    if item.get("person_id"):
        p = db.get(Person, item["person_id"])
        return p.name if p else str(item["person_id"])
    return item.get("person_name", "?") + " (not yet in the corpus)"


def _already(db: Session, project_id: int, kind: str, **match) -> bool:
    for p in db.scalars(select(Proposal).where(Proposal.project_id == project_id, Proposal.kind == kind,
                                               Proposal.status == "pending")):
        pl = json.loads(p.payload or "{}")
        if all(pl.get(k) == v for k, v in match.items()):
            return True
    return False


def _finish(db, project: Project, ai_meta: dict, proposals: list[Proposal], skipped: int, message: str = "") -> dict:
    from ..queue import out

    db.commit()
    applied = sum(1 for p in proposals if p.status == "auto_applied")
    if not message:
        message = ("No new suggestions." if not proposals else
                   f"{len(proposals)} suggestion(s) applied (Autopilot is on)." if applied else
                   f"{len(proposals)} suggestion(s) added to the review queue.")
    return {"ai": ai_meta, "proposals": [out(p) for p in proposals], "queued": len(proposals) - applied, "applied": applied,
            "skipped": skipped, "message": message}


# ---------------------------------------------------------------- actions

def suggest_members(db: Session, project: Project, school_id: int, *, seeds: list[int] | None = None, use_ai: bool = True,
                    limit: int = 8) -> dict:
    """Grow from thinkers: more members for a school, from the people its members are co-cited with."""
    s = core.get_school(db, project.id, school_id)
    have = set(db.scalars(select(SchoolMember.person_id).where(SchoolMember.school_id == school_id)))
    seed_set = set(seeds or core.cone_person_ids(db, project.id, school_id, True))
    cands = cocitation_candidates(db, project.id, seed_set, exclude=have, limit=max(limit * 2, 12))
    by_id = {c["person_id"]: c for c in cands}

    def rules():
        return {"members": [{"person_id": c["person_id"], "circle": "member" if c["score"] >= 0.5 else "associate",
                             "why": c["detail"], "score": c["score"]} for c in cands[:limit]]}

    prompt = (f"School: {s.name}. {s.description}\nCurrent members: {', '.join(core_names(db, seed_set))}\n"
              "Candidates (person: co-citation score, texts co-citing):\n" +
              "\n".join(f"- {c['name']}: {c['score']}, {c['texts_co']} texts" for c in cands) +
              f'\n\nChoose up to {limit} people who really belong to this school of thought. You may add up to 5 well-known '
              'figures not in the list. JSON: {"members":[{"name":"Surname, Given","circle":"founder|member|associate","why":"one sentence"}]}')
    res = ai.run(db, "schools.grow", SYSTEM, prompt, as_json=True, bulk=False, fallback=rules, use_llm=use_ai, max_tokens=1200)
    items = _summary_members(db, project.id, (res.data or {}).get("members") if isinstance(res.data, dict) else [])
    group, made, skipped = f"Suggest members: {s.name}", [], 0
    for it in items:
        if it.get("person_id") and (it["person_id"] in have or _already(db, project.id, "schools.add_member", school_id=school_id, person_id=it["person_id"])):
            skipped += 1
            continue
        c = by_id.get(it.get("person_id"))
        detail = it["why"] or (c["detail"] if c else "")
        if res.method == "llm" and c:
            detail = f"{it['why']}\nCo-citation evidence: {c['detail']}".strip()
        made.append(propose(db, project, "schools.add_member", f"Add {_person_name(db, it)} to {s.name} as {it['circle']}",
                            {"school_id": school_id, **it, "source": _label(res), "note": it["why"][:300]},
                            detail=detail, source=_label(res), group=group))
    return _finish(db, project, res.as_dict(), made, skipped)


def core_names(db: Session, ids) -> list[str]:
    return [p.name for p in db.scalars(select(Person).where(Person.id.in_(list(ids))))] if ids else []


def _new_school_proposal(db, project, res, name, description, items, group, summary, extra=None) -> dict:
    payload = {"name": name, "description": description, "members": items, "parent_ids": [], "child_ids": [],
               "source": _label(res), **(extra or {})}
    if db.scalar(select(School.id).where(School.project_id == project.id, School.name == name)) is None and _already(db, project.id, "schools.add_school", name=name):
        return _finish(db, project, res.as_dict(), [], 1)
    detail = f"{description}\n\nMembers: " + "; ".join(f"{_person_name(db, i)} ({i['circle']})" for i in items)
    p = propose(db, project, "schools.add_school", summary, payload, detail=detail, source=_label(res), group=group)
    return _finish(db, project, res.as_dict(), [p], 0)


def grow_new_school(db: Session, project: Project, person_ids: list[int], *, name: str | None = None, use_ai: bool = True,
                    derive: bool = False, limit: int = 7) -> dict:
    """Grow from thinkers / Derive from entity: a new school around the given people and the people co-cited with them."""
    if not person_ids:
        return _finish(db, project, {"method": "heuristic", "provider": "none", "model": None, "cost_usd": 0, "note": "no starting people"}, [], 0, "Choose at least one person.")
    seeds = set(person_ids)
    names = core_names(db, seeds)
    cands = cocitation_candidates(db, project.id, seeds, limit=limit * 2)
    surnames = [n.split(",")[0] for n in names]
    base_name = name or (f"{surnames[0]} school" if len(surnames) == 1 else "Circle of " + ", ".join(surnames[:3]))

    def rules():
        return {"name": base_name,
                "description": f"Built from co-citation: people cited in the same held texts as {', '.join(names)}.",
                "members": [{"person_id": p, "circle": "founder", "why": "starting point"} for p in seeds] +
                           [{"person_id": c["person_id"], "circle": "member" if c["score"] >= 0.5 else "associate", "why": c["detail"]}
                            for c in cands[:limit]]}

    prompt = (f"Starting people: {', '.join(names)}.\nPeople co-cited with them in the corpus (score):\n" +
              "\n".join(f"- {c['name']}: {c['score']}" for c in cands) +
              '\n\nName the school of thought they form, describe it in one sentence, and list its members (the starting people '
              'plus the candidates who belong; up to 5 further figures allowed). JSON: {"name":"...","description":"...",'
              '"members":[{"name":"Surname, Given","circle":"founder|member|associate","why":"..."}]}')
    res = ai.run(db, "schools.derive" if derive else "schools.grow", SYSTEM, prompt, as_json=True, bulk=False, fallback=rules,
                 use_llm=use_ai, max_tokens=1500)
    d = res.data if isinstance(res.data, dict) else rules()
    items = _summary_members(db, project.id, d.get("members"))
    for p in seeds:  # the starting people are always members
        if not any(i.get("person_id") == p for i in items):
            items.insert(0, {"person_id": p, "circle": "founder", "why": "starting point"})
    nm = (d.get("name") or base_name).strip() or base_name
    label = ("Derive from " + names[0]) if derive and names else "Grow from thinkers"
    return _new_school_proposal(db, project, res, nm, d.get("description") or "", items, label,
                                f"Add school “{nm}” with {len(items)} members")


def discover_school(db: Session, project: Project, phrase: str, *, use_ai: bool = True, limit: int = 8) -> dict:
    """Discover a school of thought from a phrase: who is cited where the corpus talks about it."""
    phrase = phrase.strip()
    if not phrase:
        return _finish(db, project, {"method": "heuristic", "provider": "none", "model": None, "cost_usd": 0, "note": ""}, [], 0, "Type a phrase first.")
    stop = {"school", "thought", "theory", "of", "the", "and", "in", "on", "a", "an", "approach", "tradition"}
    terms = [t for t in re.findall(r"[a-zà-ÿ]{3,}", phrase.lower()) if t not in stop]
    corpus = Corpus(db, project.id)
    hit_pages: dict[int, set[int]] = defaultdict(set)
    if terms:
        for wid, page, text in db.execute(select(TextChunk.work_id, TextChunk.page, TextChunk.text).where(TextChunk.work_id.in_(list(corpus.works)))):
            low = text.lower()
            if any(t in low for t in terms):
                hit_pages[wid].add(page)
    score: dict[int, int] = defaultdict(int)
    for e in corpus.events:
        if e.page in hit_pages.get(e.work_id, ()):
            score[e.person_id] += 1
    ranked = sorted(score.items(), key=lambda kv: (-kv[1], corpus.name(kv[0])))
    n_pages = sum(len(v) for v in hit_pages.values())
    title = phrase if any(c.isupper() for c in phrase) else phrase[:1].upper() + phrase[1:]

    def rules():
        return {"name": title, "description": f"People most cited on the {n_pages} page(s) of held texts that mention “{phrase}”.",
                "members": [{"person_id": p, "circle": "member" if i < 3 else "associate",
                             "why": f"cited {n} time(s) on pages that mention “{phrase}”"} for i, (p, n) in enumerate(ranked[:limit])]}

    top_people = sorted({e.person_id for e in corpus.events}, key=lambda p: -sum(1 for e in corpus.events if e.person_id == p))[:80]
    prompt = (f"Phrase: “{phrase}”.\nPersons cited in the corpus: {'; '.join(corpus.name(p) for p in top_people)}.\n"
              "Pages mentioning the phrase cite most: " + "; ".join(f"{corpus.name(p)} ({n})" for p, n in ranked[:12]) +
              '\n\nPropose a school of thought for this phrase: a name, one-sentence description, and members (prefer persons from the '
              'corpus; up to 5 outside figures allowed). JSON: {"name":"...","description":"...","members":[{"name":"Surname, Given",'
              '"circle":"founder|member|associate","why":"..."}]}')
    res = ai.run(db, "schools.discover", SYSTEM, prompt, as_json=True, bulk=False, fallback=rules, use_llm=use_ai, max_tokens=1500)
    d = res.data if isinstance(res.data, dict) else rules()
    items = _summary_members(db, project.id, d.get("members"))
    if not items:
        return _finish(db, project, res.as_dict(), [], 0, f"Nothing in the held texts matches “{phrase}”.")
    nm = (d.get("name") or title).strip() or title
    return _new_school_proposal(db, project, res, nm, d.get("description") or "", items, f"Discover school: {phrase}",
                                f"Add school “{nm}” with {len(items)} members")


def extend_tree(db: Session, project: Project, school_id: int, *, use_ai: bool = True) -> dict:
    """Extend the tree: sub-schools from co-citation clusters of a school's members, and links to schools that overlap it."""
    s = core.get_school(db, project.id, school_id)
    mem = {m.person_id: m for m in db.scalars(select(SchoolMember).where(SchoolMember.school_id == school_id))}
    counts = _event_counts(db, project.id, mem)
    clusters = cluster_members(db, project.id, list(mem)) if len(mem) >= 4 else []
    nm = lambda p: db.get(Person, p).name  # noqa: E731

    def cname(c):
        top = sorted(c, key=lambda p: -counts.get(p, 0))[:2]
        return f"{s.name}: {' & '.join(nm(p).split(',')[0] for p in top)} strand"

    def rules():
        return {"subschools": [{"name": cname(c), "description": f"A strand of {s.name}: members cited together in the same held texts.",
                                "members": [{"person_id": p, "circle": mem[p].circle, "why": "co-cited with the others in this strand"} for p in c]}
                               for c in clusters]}

    prompt = (f"School: {s.name}. {s.description}\nMembers: {'; '.join(nm(p) for p in mem)}\n"
              "Members grouped by co-citation: " + " | ".join(", ".join(nm(p) for p in c) for c in clusters) +
              '\n\nPropose sub-schools (refine or rename the groups; each needs 2+ of these members) and, if useful, one parent school. '
              'JSON: {"subschools":[{"name":"...","description":"...","members":[{"name":"Surname, Given","circle":"member"}]}],'
              '"parent":{"name":"...","description":"..."} or null}')
    res = ai.run(db, "schools.extend", SYSTEM, prompt, as_json=True, bulk=False, fallback=rules, use_llm=use_ai, max_tokens=1500)
    d = res.data if isinstance(res.data, dict) else rules()
    group, made, skipped = f"Extend the tree: {s.name}", [], 0
    for sub in d.get("subschools") or []:
        items = [i for i in _summary_members(db, project.id, sub.get("members")) if i.get("person_id") in mem]
        name = (sub.get("name") or "").strip()
        if len(items) < 2 or not name:
            continue
        if db.scalar(select(School.id).where(School.project_id == project.id, School.name == name)) or _already(db, project.id, "schools.add_school", name=name):
            skipped += 1
            continue
        made.append(propose(db, project, "schools.add_school", f"Add sub-school “{name}” under {s.name} ({len(items)} members)",
                            {"name": name, "description": sub.get("description") or "", "members": items, "parent_ids": [school_id],
                             "child_ids": [], "source": _label(res)},
                            detail=(sub.get("description") or "") + "\nMembers: " + "; ".join(_person_name(db, i) for i in items),
                            source=_label(res), group=group))
    par = d.get("parent") if isinstance(d.get("parent"), dict) else None
    if par and par.get("name") and not db.scalar(select(School.id).where(School.project_id == project.id, School.name == par["name"])):
        made.append(propose(db, project, "schools.add_school", f"Add parent school “{par['name']}” above {s.name}",
                            {"name": par["name"], "description": par.get("description") or "", "members": [], "parent_ids": [],
                             "child_ids": [school_id], "source": _label(res)}, detail=par.get("description") or "",
                            source=_label(res), group=group))
    for e in overlap_edges(db, project.id, school_id):  # rule-based: schools whose members mostly sit inside this one
        if _already(db, project.id, "schools.add_edge", parent_id=e["parent_id"], child_id=e["child_id"]):
            skipped += 1
            continue
        made.append(propose(db, project, "schools.add_edge", e["summary"], {"parent_id": e["parent_id"], "child_id": e["child_id"], "source": "heuristic"},
                            detail=e["detail"], source="heuristic", group=group))
    return _finish(db, project, res.as_dict(), made, skipped, "" if made or skipped else
                   "No new structure found: this school has too few members to split, and no other school overlaps it.")


def overlap_edges(db: Session, project_id: int, school_id: int) -> list[dict]:
    """Schools sharing at least 80% of the smaller one's members, not yet related: suggest the larger as the parent."""
    lst = {s["id"]: s for s in core.school_list(db, project_id)}
    mem: dict[int, set[int]] = defaultdict(set)
    for sid, pid in db.execute(select(SchoolMember.school_id, SchoolMember.person_id).where(SchoolMember.project_id == project_id)):
        mem[sid].add(pid)
    me, out = mem[school_id], []
    for oid, o in lst.items():
        if oid == school_id or not me or not mem[oid]:
            continue
        small, big = (school_id, oid) if len(me) <= len(mem[oid]) else (oid, school_id)
        shared = len(mem[small] & mem[big])
        if shared / len(mem[small]) < 0.8 or len(mem[small]) == len(mem[big]):
            continue
        if big in core.ancestors(db, project_id, small) or small in core.descendants(db, project_id, big) or big in core.descendants(db, project_id, small):
            continue
        out.append({"parent_id": big, "child_id": small, "summary": f"Make “{lst[small]['name']}” a sub-school of “{lst[big]['name']}”",
                    "detail": f"{shared} of the {len(mem[small])} members of “{lst[small]['name']}” are also members of “{lst[big]['name']}”."})
    return out
