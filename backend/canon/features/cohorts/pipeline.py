"""The cohort pipeline: plan, name members, check against the ledger, dossiers, synthesis memo.

Every AI step goes through canon.ai.run with a rule-based fallback, so the whole pipeline works with no provider.
Each step logs its model and cost on the cohort and refuses to run when it would pass the spending cap.
"""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ... import ai
from ...models import CitationEvent, Person, TextChunk, Thinker, Work
from ...names import compatible, first_given, fold, parse_name
from ...store import Resolver
from ..projects import Project
from ..queue import propose, register
from .models import CIRCLES, Cohort, CohortMember, now

STOP = {"the", "and", "for", "of", "in", "on", "a", "an", "to", "with", "school", "tradition", "debate", "about",
        "from", "that", "this", "its", "their", "between", "versus", "vs"}
CRITIC_RE = re.compile(r"\b(critici[sz]|objection|objects? to|fails?|flaw|mistaken|overlook|neglect|ignores?|"
                       r"misread|misunderstand|challenge[sd]?|however|rejects?|refut)", re.I)
SYSTEM = ("You are a careful historian of ideas helping a scholar test a named school or debate against one thinker. "
          "Use only the evidence you are given; say so when evidence is thin.")


class CapExceeded(Exception):
    pass


def jload(s, default):
    try:
        return json.loads(s) if s else default
    except ValueError:
        return default


def natural(name: str) -> str:
    """'Reyes, Tomas' -> 'Tomas Reyes', for running prose."""
    sur, _, giv = name.partition(",")
    return f"{giv.strip()} {sur.strip()}".strip()


def phrase_words(phrase: str) -> list[str]:
    return [w for w in re.findall(r"[a-z]{3,}", fold(phrase)) if w not in STOP]


# ---------------------------------------------------------------- ledger facts

def thinker_of(db: Session, c: Cohort) -> Thinker:
    return db.get(Thinker, c.thinker_id)


def _events(db: Session, thinker: Thinker, person_id: int | None = None):
    q = (select(CitationEvent, Work).join(Work, Work.id == CitationEvent.work_id)
         .where(Work.thinker_id == thinker.id, CitationEvent.status != "rejected", CitationEvent.person_id.is_not(None),
                CitationEvent.person_id != thinker.person_id))
    if person_id is not None:
        q = q.where(CitationEvent.person_id == person_id)
    return db.execute(q.order_by(Work.year, Work.id, CitationEvent.page, CitationEvent.id)).all()


def person_stats(db: Session, thinker: Thinker, person_id: int) -> dict:
    rows = _events(db, thinker, person_id)
    years = [w.year for _, w in rows if w.year]
    held = db.scalar(select(func.count()).select_from(Work).join(Thinker, Thinker.id == Work.thinker_id)
                     .where(Thinker.person_id == person_id)) or 0
    lenses = []
    if any(e.note_text for e, _ in rows):
        lenses.append("accuracy")
    if len({w.id for _, w in rows}) >= 2 and len(set(years)) >= 2:
        lenses.append("reception")
    if any(CRITIC_RE.search(e.snippet or "") for e, _ in rows):
        lenses.append("criticism")
    return {"events": len(rows), "texts": len({w.id for _, w in rows}), "year_first": min(years) if years else None,
            "year_last": max(years) if years else None, "works_cited": len({e.cited_work_id for e, _ in rows if e.cited_work_id}),
            "works_held": held, "lenses": lenses}


def passages(db: Session, thinker: Thinker, person_id: int) -> list[dict]:
    out = []
    printed = {}
    for e, w in _events(db, thinker, person_id):
        key = (w.id, e.page)
        if key not in printed:
            printed[key] = db.scalar(select(TextChunk.printed_page).where(TextChunk.work_id == w.id, TextChunk.page == e.page))
        out.append({"event_id": e.id, "work_id": w.id, "work": w.title, "year": w.year, "page": e.page,
                    "printed_page": printed[key], "location": e.location, "form": e.form, "snippet": e.snippet or "",
                    "note_text": e.note_text or ""})
    return out


def corpus_summary(db: Session, thinker: Thinker, top: int = 40) -> dict:
    works = db.scalars(select(Work).where(Work.thinker_id == thinker.id).order_by(Work.year)).all()
    rows = _events(db, thinker)
    per: dict[int, dict] = defaultdict(lambda: {"events": 0, "texts": set()})
    for e, w in rows:
        per[e.person_id]["events"] += 1
        per[e.person_id]["texts"].add(w.id)
    names = {p.id: p.name for p in db.scalars(select(Person).where(Person.id.in_(list(per))))} if per else {}
    ranked = sorted(per.items(), key=lambda kv: (-kv[1]["events"], -len(kv[1]["texts"])))[:top]
    years = [w.year for w in works if w.year]
    return {"works": works, "n_events": len(rows), "years": (min(years), max(years)) if years else None,
            "top": [{"person_id": pid, "name": names.get(pid, "?"), "events": d["events"], "texts": len(d["texts"])}
                    for pid, d in ranked]}


# ---------------------------------------------------------------- names

def resolve_person(db: Session, thinker: Thinker, name: str) -> tuple[Person | None, str]:
    """Match a proposed name to a Person already in the corpus (never creates one). Returns (person, match note)."""
    parsed = parse_name(name)
    if not parsed:
        return None, "name not understood"
    surname, given = parsed
    res = Resolver(db)
    rows = db.scalars(select(Person).where(func.lower(Person.surname) == surname.lower())).all()
    if not rows:
        return None, "no one by this surname in the corpus"
    if given:
        exact = [r for r in rows if first_given(r.given) == first_given(given) and r.given]
        if len(exact) >= 1 and (len(first_given(given)) > 1):
            return exact[0], "exact name match"
        hits = [r for r in rows if compatible(first_given(given), first_given(r.given))]
        if len(hits) == 1:
            return hits[0], "matched by initial"
        if len(hits) > 1:
            cited = Counter(e.person_id for e, _ in _events(db, thinker) if e.person_id in {h.id for h in hits})
            return max(hits, key=lambda h: cited.get(h.id, 0)), "ambiguous: matched the most-cited namesake"
        return None, f"surname found, but no one named {given}"
    p = res.by_surname(surname)
    return (p, "matched by surname only") if p else (None, "no match")


def add_member(db: Session, c: Cohort, name: str, circle: str = "member", origin: str = "human", why: str = "",
               person_id: int | None = None) -> CohortMember | None:
    """Add one member (None if already there). Resolves the name to a Person when it can."""
    thinker = thinker_of(db, c)
    circle = circle if circle in CIRCLES else "member"
    person, note = (db.get(Person, person_id), "chosen from the ledger") if person_id else resolve_person(db, thinker, name)
    if person and person.id == thinker.person_id:
        return None
    existing = db.scalars(select(CohortMember).where(CohortMember.cohort_id == c.id)).all()
    for m in existing:
        if (person and m.person_id == person.id) or fold(m.name) == fold(name):
            return None
    m = CohortMember(cohort_id=c.id, person_id=person.id if person else None, name=person.name if person else name.strip(),
                     circle=circle, origin=origin, why=why[:600], match_note=note)
    db.add(m)
    db.flush()
    return m


def _apply_add(db: Session, project_id: int, payload: dict) -> dict:
    c = db.get(Cohort, payload["cohort_id"])
    m = add_member(db, c, payload["name"], payload.get("circle", "member"), payload.get("origin", "ai"), payload.get("why", ""),
                   payload.get("person_id")) if c else None
    return {"member_id": m.id if m else None}


def _undo_add(db: Session, project_id: int, payload: dict, info: dict):
    m = db.get(CohortMember, info.get("member_id")) if info.get("member_id") else None
    if m:
        db.delete(m)


register("cohorts.add_member", _apply_add, _undo_add, label="Add a member to a cohort")


# ---------------------------------------------------------------- budget plumbing

def budget_of(c: Cohort) -> ai.Budget:
    return ai.Budget(cap_usd=c.cap_usd, spent_usd=c.spent_usd)


def check_cap(c: Cohort, est: float):
    if c.spent_usd + est > c.cap_usd + 1e-9:
        raise CapExceeded(f"This step would pass the spending cap: ≈ ${est:.2f} (cap ${c.cap_usd:.2f}, spent ${c.spent_usd:.2f}).")


def record(c: Cohort, step: str, res: ai.AIResult, spent: float):
    steps = jload(c.steps, {})
    prev = steps.get(step, {})
    steps[step] = {**res.as_dict(), "at": now().isoformat(),
                   "cost_usd": round(res.cost_usd + (prev.get("cost_usd", 0.0) if step == "dossiers" else 0.0), 5)}
    c.steps = json.dumps(steps)
    c.spent_usd = spent


def derive_status(db: Session, c: Cohort) -> str:
    if c.status == "stopped":
        return "stopped"
    ms = db.scalars(select(CohortMember).where(CohortMember.cohort_id == c.id)).all()
    if c.memo:
        return "done"
    if any(m.dossier for m in ms):
        return "dossiers"
    if ms and all(m.checked for m in ms):
        return "checked"
    if ms:
        return "members"
    return "planned" if c.plan else "draft"


def kept(db: Session, c: Cohort, engaged_only=False) -> list[CohortMember]:
    ms = db.scalars(select(CohortMember).where(CohortMember.cohort_id == c.id, CohortMember.decision == "keep")
                    .order_by(CohortMember.id)).all()
    return [m for m in ms if m.engaged] if engaged_only else ms


# ---------------------------------------------------------------- step 1: plan

def plan_prompt(db: Session, c: Cohort) -> str:
    t, s = thinker_of(db, c), corpus_summary(db, thinker_of(db, c), 15)
    top = "; ".join(f"{p['name']} ({p['events']})" for p in s["top"])
    yrs = f"{s['years'][0]}-{s['years'][1]}" if s["years"] else "n/a"
    return (f"Write a short research plan (under 250 words, plain prose, numbered steps) for testing the phrase "
            f"\"{c.phrase}\" against the thinker {t.name}. We hold {len(s['works'])} of their texts ({yrs}) with "
            f"{s['n_events']} citations of other people. Most-cited people: {top}. The plan must say who counts as a member "
            f"of the group, what to look for in the thinker's citations (how often, where, in what spirit), and what would "
            f"count as agreement or break.")


def plan_fallback(db: Session, c: Cohort) -> str:
    t, s = thinker_of(db, c), corpus_summary(db, thinker_of(db, c), 5)
    yrs = f"{s['years'][0]}-{s['years'][1]}" if s["years"] else "all years"
    top = ", ".join(p["name"] for p in s["top"][:5]) or "none yet"
    return (f"Plan for testing \"{c.phrase}\" against {t.name} (rule-based outline).\n"
            f"1. Name the group: list the founders, core members and associates of \"{c.phrase}\".\n"
            f"2. Match every name to the people in {t.name}'s ledger ({s['n_events']} citations of others in "
            f"{len(s['works'])} texts, {yrs}). Doubtful matches stay flagged.\n"
            f"3. Check each member: engaged (cited at least once) or never cited.\n"
            f"4. For each engaged member, read the passages where {t.name} cites them: how often, in which texts and "
            f"years, in notes or in the text, with what verb.\n"
            f"5. Compare across members. The most-cited people overall are {top}; ask whether the group's members are "
            f"among them. Agreement means repeated, substantive citation; a break means citation only in passing or only "
            f"to disagree.")


def step_plan(db: Session, c: Cohort) -> ai.AIResult:
    prompt = plan_prompt(db, c)
    check_cap(c, ai.estimate(SYSTEM + prompt, 900, bulk=False))
    b = budget_of(c)
    try:
        res = ai.run(db, "cohorts.plan", SYSTEM, prompt, bulk=False, max_tokens=900, budget=b,
                     fallback=lambda: plan_fallback(db, c))
    except ai.BudgetExceeded as e:
        raise CapExceeded(str(e))
    c.plan = (res.text or str(res.data)).strip()
    c.plan_model = res.label
    record(c, "plan", res, b.spent_usd)
    return res


# ---------------------------------------------------------------- step 2: members

def _best_school(db: Session, project: Project, phrase: str):
    from canon.features.schools import cone_person_ids, school_list  # built in parallel; may be absent

    words = set(phrase_words(phrase))
    best, score = None, 0
    for s in school_list(db, project.id):
        sid = s["id"] if isinstance(s, dict) else getattr(s, "id")
        name = s["name"] if isinstance(s, dict) else getattr(s, "name")
        sc = len(words & set(phrase_words(name)))
        if sc > score:
            best, score = (sid, name), sc
    if not best:
        return None
    return best[1], list(cone_person_ids(db, project.id, best[0], cone=True))


def cocited(db: Session, thinker: Thinker, phrase: str, limit: int = 8) -> list[dict]:
    """People the thinker cites most where the phrase's words also occur on the page."""
    words = phrase_words(phrase)
    rows = _events(db, thinker)
    pages = {(ch.work_id, ch.page): fold(ch.text) for ch in db.scalars(
        select(TextChunk).where(TextChunk.work_id.in_({w.id for _, w in rows})))} if rows else {}
    score: Counter = Counter()
    total: Counter = Counter()
    for e, w in rows:
        total[e.person_id] += 1
        hay = fold(e.snippet or "") + " " + pages.get((w.id, e.page), "")
        hits = sum(1 for wd in words if wd[:5] in hay)
        if hits:
            score[e.person_id] += hits
    pick = [pid for pid, _ in score.most_common(limit)] or [pid for pid, _ in total.most_common(limit)]
    return [{"person_id": pid, "score": score.get(pid, 0)} for pid in pick]


def step_members(db: Session, c: Cohort, project: Project) -> ai.AIResult:
    thinker = thinker_of(db, c)
    s = corpus_summary(db, thinker, 40)
    cands = "; ".join(p["name"] for p in s["top"])
    prompt = (f"The phrase \"{c.phrase}\" names a school, tradition or debate that we want to test against "
              f"{thinker.name}. Name its 6 to 12 members as JSON: [{{\"name\": \"Surname, Given\", \"circle\": "
              f"\"founder|member|associate\", \"why\": \"one sentence\"}}]. Include people who may never be cited by "
              f"{thinker.name}; do not include {thinker.name}. People {thinker.name} cites most (for reference only, "
              f"not a limit): {cands}.")
    check_cap(c, ai.estimate(SYSTEM + prompt, 1200, bulk=False))
    b = budget_of(c)
    origin = {"v": "rule"}

    def fallback():
        try:
            hit = _best_school(db, project, c.phrase)
        except Exception:  # no school feature, or it failed: use the ledger instead
            hit = None
        if hit:
            origin["v"] = "school"
            sname, pids = hit
            people = {p.id: p for p in db.scalars(select(Person).where(Person.id.in_(pids)))} if pids else {}
            return [{"name": p.name, "circle": "member", "why": f"Member of the school \"{sname}\"", "person_id": p.id}
                    for p in people.values() if p.id != thinker.person_id]
        co = cocited(db, thinker, c.phrase)
        names = {p.id: p.name for p in db.scalars(select(Person).where(Person.id.in_([x["person_id"] for x in co])))} if co else {}
        out = []
        for i, x in enumerate(co):
            circle = "founder" if i == 0 else ("member" if i < 4 else "associate")
            why = (f"Cited by {natural(thinker.name)} on pages that also use the words of \"{c.phrase}\" ({x['score']} word matches)"
                   if x["score"] else f"Among the people {natural(thinker.name)} cites most")
            out.append({"name": names.get(x["person_id"], "?"), "circle": circle, "why": why, "person_id": x["person_id"]})
        return out

    try:
        res = ai.run(db, "cohorts.members", SYSTEM, prompt, bulk=False, as_json=True, max_tokens=1200, budget=b,
                     fallback=fallback)
    except ai.BudgetExceeded as e:
        raise CapExceeded(str(e))
    data = res.data.get("members") if isinstance(res.data, dict) else res.data
    kind = "ai" if res.method == "llm" else origin["v"]
    n = 0
    for it in data if isinstance(data, list) else []:
        if not isinstance(it, dict) or not it.get("name") or not parse_name(str(it["name"])):
            continue
        propose(db, project, "cohorts.add_member", f"Add {it['name']} to the cohort \"{c.phrase}\"",
                {"cohort_id": c.id, "name": str(it["name"]), "circle": it.get("circle", "member"), "origin": kind,
                 "why": str(it.get("why", "")), "person_id": it.get("person_id")},
                detail=str(it.get("why", "")), source=res.label, group=f"Cohort members: {c.phrase}"[:120], autopilot=True)
        n += 1
    record(c, "members", res, b.spent_usd)
    res.extra["added"] = n
    return res


# ---------------------------------------------------------------- step 3: check

def step_check(db: Session, c: Cohort) -> dict:
    thinker = thinker_of(db, c)
    for m in db.scalars(select(CohortMember).where(CohortMember.cohort_id == c.id)):
        if m.person_id is None:
            p, note = resolve_person(db, thinker, m.name)
            if p:
                m.person_id, m.name, m.match_note = p.id, p.name, note
            elif not m.match_note:
                m.match_note = note
        st = person_stats(db, thinker, m.person_id) if m.person_id else {
            "events": 0, "texts": 0, "year_first": None, "year_last": None, "works_cited": 0, "works_held": 0, "lenses": []}
        m.events, m.texts, m.year_first, m.year_last = st["events"], st["texts"], st["year_first"], st["year_last"]
        m.works_cited, m.works_held, m.lenses = st["works_cited"], st["works_held"], json.dumps(st["lenses"])
        m.engaged, m.checked = st["events"] > 0, True
    db.flush()
    steps = jload(c.steps, {})
    steps["check"] = {"method": "heuristic", "provider": "none", "model": None, "cost_usd": 0.0,
                      "note": "checked against the ledger", "at": now().isoformat()}
    c.steps = json.dumps(steps)
    ms = db.scalars(select(CohortMember).where(CohortMember.cohort_id == c.id)).all()
    return {"engaged": sum(m.engaged for m in ms), "never_cited": sum(not m.engaged for m in ms)}


# ---------------------------------------------------------------- step 4: dossiers

def distinct_places(ps: list[dict]) -> list[dict]:
    """One passage per (text, page): a footnote and its in-text marker point at the same place."""
    seen, out = set(), []
    for p in ps:
        if (p["work_id"], p["page"]) not in seen:
            seen.add((p["work_id"], p["page"]))
            out.append(p)
    return out


def _cite_line(p: dict) -> str:
    page = p["printed_page"] or p["page"]
    return f"{p['work']} ({p['year']}), p. {page}, {p['location'].replace('_', ' ')}"


def dossier_prompt(c: Cohort, thinker: Thinker, m: CohortMember, ps: list[dict]) -> str:
    body = "\n".join(f"- [{_cite_line(p)}] {p['snippet'][:350]}" for p in distinct_places(ps)[:12])
    return (f"In 120 to 200 words of plain prose, describe how {thinker.name} uses {m.name} in relation to \"{c.phrase}\": "
            f"how often and where {m.name} is cited, in what spirit (builds on, criticises, passing mention), and what "
            f"changes over time. Cite pages as (short title, p. N). Use only these passages, which are all the places "
            f"{thinker.name} cites {m.name}:\n{body}")


def dossier_fallback(c: Cohort, thinker: Thinker, m: CohortMember, ps: list[dict]) -> str:
    locs = Counter(p["location"].replace("_", " ") for p in ps)
    forms = Counter(p["form"].replace("_", " ") for p in ps)
    yrs = f"{m.year_first}-{m.year_last}" if m.year_first != m.year_last else str(m.year_first)
    places = distinct_places(ps)
    lines = [f"{natural(thinker.name)} cites {natural(m.name)} {m.events} times in {m.texts} text{'s' if m.texts != 1 else ''} ({yrs}), "
             f"citing {m.works_cited} distinct work{'s' if m.works_cited != 1 else ''}. "
             f"Where: {', '.join(f'{n} {k}' for k, n in locs.most_common())}. "
             f"How named: {', '.join(f'{n} {k}' for k, n in forms.most_common())}.", "", f"Passages ({len(places)} places):"]
    for p in places[:12]:
        lines.append(f"- {_cite_line(p)}: {p['snippet'][:300]}")
    if len(places) > 12:
        lines.append(f"- … and {len(places) - 12} more places in the ledger.")
    return "\n".join(lines)


def estimate_dossiers(db: Session, c: Cohort, only_pending=True) -> float:
    thinker = thinker_of(db, c)
    total = 0.0
    for m in kept(db, c, engaged_only=any(x.checked for x in kept(db, c))):
        if only_pending and m.dossier:
            continue
        ps = passages(db, thinker, m.person_id) if m.person_id else []
        total += ai.estimate(SYSTEM + dossier_prompt(c, thinker, m, ps), 700, bulk=True)
    return total


def make_dossier(db: Session, c: Cohort, m: CohortMember, b: ai.Budget) -> ai.AIResult:
    thinker = thinker_of(db, c)
    ps = passages(db, thinker, m.person_id) if m.person_id else []
    prompt = dossier_prompt(c, thinker, m, ps)
    check_cap(c, ai.estimate(SYSTEM + prompt, 700, bulk=True))
    try:
        res = ai.run(db, "cohorts.dossier", SYSTEM, prompt, bulk=True, max_tokens=700, budget=b,
                     fallback=lambda: dossier_fallback(c, thinker, m, ps))
    except ai.BudgetExceeded as e:
        raise CapExceeded(str(e))
    m.dossier = (res.text or str(res.data)).strip()
    m.dossier_model, m.dossier_cost, m.pair_status = res.label, round(res.cost_usd, 5), "done"
    c.spent_usd = b.spent_usd
    return res


def step_dossiers(db: Session, c: Cohort) -> dict:
    b = budget_of(c)
    done, total_cost, last = 0, 0.0, None
    blocked = None
    for m in kept(db, c, engaged_only=True):
        if m.dossier:
            continue
        try:
            last = make_dossier(db, c, m, b)
        except CapExceeded as e:
            blocked = str(e)
            break
        done += 1
        total_cost += last.cost_usd
    if last is not None:
        record(c, "dossiers", last, b.spent_usd)
        steps = jload(c.steps, {})
        steps["dossiers"]["cost_usd"] = round(sum(x.dossier_cost for x in db.scalars(
            select(CohortMember).where(CohortMember.cohort_id == c.id))), 5)
        c.steps = json.dumps(steps)
    return {"made": done, "cost_usd": round(total_cost, 5), "blocked": blocked, "ai": last.as_dict() if last else None}


def again(db: Session, c: Cohort, m: CohortMember) -> ai.AIResult:
    step_check_one(db, c, m)
    b = budget_of(c)
    res = make_dossier(db, c, m, b)
    steps = jload(c.steps, {})
    steps["dossiers"] = {**res.as_dict(), "at": now().isoformat(), "cost_usd": round(sum(x.dossier_cost for x in db.scalars(
        select(CohortMember).where(CohortMember.cohort_id == c.id))), 5)}
    c.steps = json.dumps(steps)
    return res


def step_check_one(db: Session, c: Cohort, m: CohortMember):
    thinker = thinker_of(db, c)
    if m.person_id:
        st = person_stats(db, thinker, m.person_id)
        m.events, m.texts, m.year_first, m.year_last = st["events"], st["texts"], st["year_first"], st["year_last"]
        m.works_cited, m.works_held, m.lenses = st["works_cited"], st["works_held"], json.dumps(st["lenses"])
        m.engaged, m.checked = st["events"] > 0, True


# ---------------------------------------------------------------- step 5: synthesis memo

def memo_inputs(db: Session, c: Cohort):
    ms = [m for m in kept(db, c, engaged_only=True)]
    never = [m for m in kept(db, c) if not m.engaged and m.checked]
    return ms, never


def memo_prompt(db: Session, c: Cohort) -> str:
    t = thinker_of(db, c)
    ms, never = memo_inputs(db, c)
    body = "\n\n".join(f"### {m.name} ({m.circle}; {m.events} citations in {m.texts} texts, {m.year_first}-{m.year_last})\n"
                       f"{(m.dossier or '')[:900]}" for m in ms)
    return (f"Write a synthesis memo (300 to 500 words, markdown, short headed sections) on how {t.name} relates to "
            f"\"{c.phrase}\", using these per-member dossiers. Members never cited by {t.name}: "
            f"{', '.join(m.name for m in never) or 'none'}. Return JSON {{\"headline\": \"a one-sentence thesis\", "
            f"\"memo\": \"the memo\"}}.\n\n{body}")


def memo_fallback(db: Session, c: Cohort) -> dict:
    t = thinker_of(db, c)
    ms, never = memo_inputs(db, c)
    total = sum(m.events for m in ms) or 1
    ranked = sorted(ms, key=lambda m: -m.events)
    n_all = len(kept(db, c))
    if ranked:
        top = ranked[0]
        headline = (f"{natural(t.name)} engages {len(ms)} of {n_all} members of \"{c.phrase}\", most heavily {natural(top.name)} "
                    f"({round(100 * top.events / total)}% of their citations)")
    else:
        headline = f"{natural(t.name)} never cites any of the {n_all} members named for \"{c.phrase}\""
    lines = [f"## What the ledger shows", f"{len(ms)} of {n_all} kept members are cited by {t.name}; {len(never)} are never "
             f"cited. Together the engaged members account for {total if ms else 0} citations.", "", "## Member by member"]
    for m in ranked:
        yrs = f"{m.year_first}-{m.year_last}" if m.year_first != m.year_last else str(m.year_first)
        lines.append(f"- **{m.name}** ({m.circle}): {m.events} citations in {m.texts} texts, {yrs}; "
                     f"{m.works_cited} works cited; lenses: {', '.join(jload(m.lenses, [])) or 'none'}.")
    lines += ["", "## Never cited", ", ".join(m.name for m in never) or "No kept member is missing from the ledger.", "",
              "## Chronology"]
    for m in sorted(ms, key=lambda m: (m.year_first or 0, m.name)):
        lines.append(f"- {m.year_first}: first cited {m.name}")
    lines += ["", "## Reading", ("The citations are concentrated in the first two members; the rest are passing references."
              if len(ranked) >= 3 and sum(m.events for m in ranked[:2]) > 0.6 * total else
              "Citations are spread across the engaged members rather than concentrated in a few.")]
    return {"headline": headline, "memo": "\n".join(lines)}


def step_memo(db: Session, c: Cohort) -> ai.AIResult:
    ms, _ = memo_inputs(db, c)
    if not any(m.checked for m in kept(db, c)):
        raise ValueError("check the members against the ledger first")
    prompt = memo_prompt(db, c)
    check_cap(c, ai.estimate(SYSTEM + prompt, 1800, bulk=False))
    b = budget_of(c)
    try:
        res = ai.run(db, "cohorts.memo", SYSTEM, prompt, bulk=False, as_json=True, max_tokens=1800, budget=b,
                     fallback=lambda: memo_fallback(db, c))
    except ai.BudgetExceeded as e:
        raise CapExceeded(str(e))
    d = res.data if isinstance(res.data, dict) else {}
    if not d.get("memo"):
        d = memo_fallback(db, c)
    c.thesis, c.memo = str(d.get("headline", "")).strip(), str(d["memo"]).strip()
    record(c, "memo", res, b.spent_usd)
    return res


# ---------------------------------------------------------------- estimates and the status line

def estimates(db: Session, c: Cohort) -> dict:
    est = {"plan": 0.0 if c.plan else ai.estimate(SYSTEM + plan_prompt(db, c), 900, bulk=False),
           "members": ai.estimate(SYSTEM + "x" * 1500, 1200, bulk=False),
           "dossiers": estimate_dossiers(db, c), "memo": 0.0 if c.memo else ai.estimate(SYSTEM + memo_prompt(db, c), 1800, bulk=False)}
    if not any(m.checked for m in kept(db, c)):
        est["dossiers"] = len(kept(db, c)) * ai.estimate("x" * 3000, 700, bulk=True)
    if kept(db, c):
        est["members"] = 0.0
    est["remaining"] = round(sum(est.values()), 4)
    return {k: round(v, 4) for k, v in est.items()}


def status_line(db: Session, c: Cohort, est: dict) -> str:
    ms = kept(db, c)
    tail = f"spent ${c.spent_usd:.2f} · estimate ≈ ${est['remaining']:.2f} (cap ${c.cap_usd:.2f})"
    if not ms or not any(m.checked for m in ms):
        return f"{len(ms)} member{'s' if len(ms) != 1 else ''} · not yet checked · {tail}"
    n = sum(m.engaged for m in ms)
    return f"{n} of {len(ms)} members engaged · {len(ms) - n} never cited · {tail}"


def run_all(db: Session, c: Cohort, project: Project) -> dict:
    """Run every step that is still missing, in order, stopping at the cap."""
    ran, blocked = [], None
    try:
        if not c.plan:
            step_plan(db, c); ran.append("plan")
        if not db.scalar(select(func.count()).select_from(CohortMember).where(CohortMember.cohort_id == c.id)):
            step_members(db, c, project); ran.append("members")
        if any(not m.checked for m in db.scalars(select(CohortMember).where(CohortMember.cohort_id == c.id))):
            step_check(db, c); ran.append("check")
        if any(not m.dossier for m in kept(db, c, engaged_only=True)):
            r = step_dossiers(db, c)
            if r["made"]:
                ran.append("dossiers")
            if r["blocked"]:
                raise CapExceeded(r["blocked"])
        if not c.memo:
            step_memo(db, c); ran.append("memo")
    except CapExceeded as e:
        blocked = str(e)
    return {"ran": ran, "blocked": blocked}
