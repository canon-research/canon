"""Memo generators. Each builds a structured draft from the data (the rule-based path, which needs no AI) and, when an
AI provider is configured, hands the same facts to a language model to write it up. AI text is always flagged."""
from __future__ import annotations

from collections import Counter, defaultdict

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ... import ai
from ...models import CitationEvent, CitedWork, Person, TextChunk, Thinker, Work
from ..hypotheses.retrieval import best_excerpt, key_terms, retrieve
from ..projects import Project
from .refs import cite_cited, cite_work

WRITE_SYSTEM = ("You are a careful research assistant writing for a scholar. Use only the facts given. Keep every "
                "citation token such as [@c12] or [@w3, p. 40] exactly as written, next to the claim it supports. "
                "Write Markdown. Do not invent works, dates or quotations.")


def _pct(n: int, total: int) -> str:
    return f"{round(100 * n / total)}%" if total else "0%"


def plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def display_name(name: str) -> str:
    sur, _, given = name.partition(",")
    return f"{given.strip()} {sur.strip()}".strip()


def _years(ys: list[int]) -> str:
    ys = [y for y in ys if y]
    return "" if not ys else (str(min(ys)) if min(ys) == max(ys) else f"{min(ys)}\u2013{max(ys)}")


def page_label(db: Session, work_id: int, page: int) -> str:
    pp = db.scalar(select(TextChunk.printed_page).where(TextChunk.work_id == work_id, TextChunk.page == page))
    return pp or str(page)


# ---------------------------------------------------------------- facts from citation events

def thinker_facts(db: Session, t: Thinker) -> dict:
    rows = db.execute(select(CitationEvent, Work).join(Work, Work.id == CitationEvent.work_id)
                      .where(Work.thinker_id == t.id, CitationEvent.status != "rejected",
                             CitationEvent.person_id.is_not(None))).all()
    works = db.scalars(select(Work).where(Work.thinker_id == t.id).order_by(Work.year, Work.id)).all()
    per: dict[int, dict] = defaultdict(lambda: {"events": 0, "texts": set(), "years": [], "cws": Counter()})
    selfc, locs, decades = 0, Counter(), Counter()
    for e, w in rows:
        if e.person_id == t.person_id:
            selfc += 1
            continue
        p = per[e.person_id]
        p["events"] += 1
        p["texts"].add(w.id)
        if w.year:
            p["years"].append(w.year)
            decades[w.year // 10 * 10] += 1
        if e.cited_work_id:
            p["cws"][e.cited_work_id] += 1
        locs[e.location] += 1
    names = {p.id: p.name for p in db.scalars(select(Person).where(Person.id.in_(list(per))))} if per else {}
    cws = {}
    ids = {c for p in per.values() for c in p["cws"]}
    if ids:
        cws = {c.id: c for c in db.scalars(select(CitedWork).where(CitedWork.id.in_(ids)))}
    return {"thinker": t, "works": works, "per": per, "names": names, "cws": cws, "self": selfc, "locs": locs,
            "decades": decades, "events": sum(p["events"] for p in per.values())}


def engagement_levels(db: Session, project_id: int, thinker_id: int) -> dict[int, str]:
    """Deepest engagement per cited person, when the engagement feature (built in parallel) has judgments.

    Expects `canon.features.engagement.levels_for_thinker(db, project_id, thinker_id) -> {person_id: level label}`;
    returns {} when the module or function is missing, or when it fails, so memos never depend on it."""
    try:
        from .. import engagement  # type: ignore

        fn = getattr(engagement, "levels_for_thinker", None)
        return dict(fn(db, project_id, thinker_id)) if fn else {}
    except Exception:
        return {}


def _top_work(f: dict, pid: int) -> tuple[int, int] | None:
    c = f["per"][pid]["cws"].most_common(1)
    return c[0] if c else None


# ---------------------------------------------------------------- author analysis (the CITES essay)

def author_analysis_draft(db: Session, project: Project, t: Thinker, f: dict | None = None) -> str:
    f = f or thinker_facts(db, t)
    levels = engagement_levels(db, project.id, t.id)
    per, names, works = f["per"], f["names"], f["works"]
    ranked = sorted(per.items(), key=lambda kv: (-kv[1]["events"], -len(kv[1]["texts"]), names.get(kv[0], "")))
    years = _years([w.year for w in works])
    L = [f"# Author analysis: {t.name}", "",
         f"## Overview", "",
         f"{display_name(t.name)} is represented here by {plural(len(works), 'held text')}"
         f"{f' ({years})' if years else ''}. Extraction found {plural(f['events'], 'citation event')} naming {len(per)} other "
         f"people; {plural(f['self'], 'further event')} cite{'s' if f['self'] == 1 else ''} {t.name.split(',')[0]}'s own work and "
         f"{'is' if f['self'] == 1 else 'are'} left out of the counts below.", ""]
    L += ["## Who they cite most", ""]
    for i, (pid, d) in enumerate(ranked[:10], 1):
        tw = _top_work(f, pid)
        best = ""
        if tw and f["cws"].get(tw[0]) and f["cws"][tw[0]].title:
            best = f" Most-cited work: *{f['cws'][tw[0]].title}* {cite_cited(tw[0])} ({plural(tw[1], 'event')})."
        L.append(f"{i}. **{names.get(pid, '?')}**: {d['events']} events in {len(d['texts'])} of {len(works)} texts"
                 f"{f' ({_years(d['years'])})' if d['years'] else ''}.{best}")
    if not ranked:
        L.append("No citation events have been extracted for this thinker yet.")
    if levels:
        deep = [(pid, lv) for pid, lv in levels.items() if pid in per]
        L += ["", "## Deepest engagements", "", "*Levels come from the engagement judgments in this project.*", ""]
        for pid, lv in sorted(deep, key=lambda x: -per[x[0]]["events"])[:8]:
            L.append(f"- **{names.get(pid, '?')}**: {lv} ({plural(per[pid]['events'], 'event')} in {plural(len(per[pid]['texts']), 'text')})")
    else:
        L += ["", "## Most-cited works", "", "*No engagement judgments exist yet, so works are ranked by how often they are cited.*", ""]
        wc = Counter()
        for p in per.values():
            wc.update(p["cws"])
        for cid, n in wc.most_common(8):
            cw = f["cws"].get(cid)
            if cw and cw.title:
                L.append(f"- {cite_cited(cid)}: {n} events in this thinker's texts")
    L += ["", "## Over time", ""]
    for dec in sorted(f["decades"]):
        ws = [w for w in works if w.year and w.year // 10 * 10 == dec]
        L.append(f"- {dec}s: {f['decades'][dec]} events across {plural(len(ws), 'text')}")
    L += ["", "## Where the citations sit", ""]
    for loc, n in f["locs"].most_common():
        L.append(f"- {loc.replace('_', ' ')}: {n} events ({_pct(n, f['events'])})")
    others = [o for o in db.scalars(select(Thinker).where(Thinker.id != t.id).order_by(Thinker.name))
              if o.id in _project_tids(db, project)]
    if others:
        L += ["", "## Overlap with other thinkers in this project", ""]
        mine = set(per)
        for o in others:
            of = thinker_facts(db, o)
            theirs = set(of["per"])
            shared = mine & theirs
            if shared:
                L.append(f"- {o.name}: {len(shared)} shared cited people (Jaccard {_pct(len(shared), len(mine | theirs))})")
    L += ["", "*This draft was assembled from citation counts by rules. It describes who is cited, not how; read the "
          "ledgers before relying on it.*"]
    return "\n".join(L) + "\n"


def _project_tids(db: Session, project: Project) -> set[int]:
    from ..projects import thinker_ids

    return set(thinker_ids(db, project.id))


def write_up(db: Session, purpose: str, draft: str, instructions: str, work_id: int | None = None):
    """Rule-based draft, or a language model's rewrite of it. Returns (text, AIResult)."""
    prompt = (f"{instructions}\n\nFacts and a structured draft (Markdown):\n\n{draft}\n\nWrite the final text in Markdown, "
              "starting with the same top-level heading. Keep all citation tokens exactly as they appear.")
    res = ai.run(db, purpose, WRITE_SYSTEM, prompt, bulk=False, fallback=lambda: draft, max_tokens=2500, work_id=work_id)
    return (res.text or draft).strip() + "\n", res


# ---------------------------------------------------------------- pair memo

def pair_memo_draft(db: Session, a: Thinker, b: Thinker) -> str:
    fa, fb = thinker_facts(db, a), thinker_facts(db, b)
    pa, pb = fa["per"], fb["per"]
    shared = set(pa) & set(pb)
    names = {**fa["names"], **fb["names"]}
    sa, sb = a.name.split(",")[0], b.name.split(",")[0]
    cwa = {c for p in pa.values() for c in p["cws"]}
    cwb = {c for p in pb.values() for c in p["cws"]}
    cws = {**fa["cws"], **fb["cws"]}
    cross_a = db.scalar(select(func.count()).select_from(CitationEvent).join(Work, Work.id == CitationEvent.work_id)
                        .where(Work.thinker_id == a.id, CitationEvent.person_id == b.person_id, CitationEvent.status != "rejected"))
    cross_b = db.scalar(select(func.count()).select_from(CitationEvent).join(Work, Work.id == CitationEvent.work_id)
                        .where(Work.thinker_id == b.id, CitationEvent.person_id == a.person_id, CitationEvent.status != "rejected"))
    L = [f"# Pair memo: {a.name} and {b.name}", "", "## Overlap", "",
         f"- {sa} cites {len(pa)} people in {plural(fa['events'], 'event')}; {sb} cites {len(pb)} people in {plural(fb['events'], 'event')} "
         f"(each one's citations of their own work are left out).",
         f"- Shared cited people: {len(shared)} (Jaccard {_pct(len(shared), len(set(pa) | set(pb)))} of the people either cites).",
         f"- Shared cited works: {len(cwa & cwb)} (Jaccard {_pct(len(cwa & cwb), len(cwa | cwb))} of the works either cites).",
         f"- {sa} cites {sb} {cross_a} time{'s' if cross_a != 1 else ''}; {sb} cites {sa} {cross_b} time{'s' if cross_b != 1 else ''}.", ""]
    L += ["## Shared citations", "", f"Ranked by the smaller of the two counts (events in {sa} | events in {sb}).", ""]
    for i, pid in enumerate(sorted(shared, key=lambda p: (-min(pa[p]["events"], pb[p]["events"]), -(pa[p]["events"] + pb[p]["events"]))), 1):
        if i > 12:
            break
        L.append(f"{i}. **{names.get(pid, '?')}**: {pa[pid]['events']} | {pb[pid]['events']} events "
                 f"({len(pa[pid]['texts'])} | {len(pb[pid]['texts'])} texts)")
    if not shared:
        L.append("No cited people are shared.")
    both_cw = sorted(cwa & cwb, key=lambda c: -sum(p["cws"].get(c, 0) for p in list(pa.values()) + list(pb.values())))
    if both_cw:
        L += ["", "## Works both cite", ""]
        for c in both_cw[:8]:
            if cws.get(c) and cws[c].title:
                L.append(f"- {cite_cited(c)}")
    for who, f, other, nm in ((sa, fa, pb, a), (sb, fb, pa, b)):
        only = sorted((p for p in f["per"] if p not in other), key=lambda p: -f["per"][p]["events"])[:8]
        L += ["", f"## Only {who} cites", ""]
        for pid in only:
            tw = _top_work(f, pid)
            work = f" Most-cited work: {cite_cited(tw[0])}." if tw and f["cws"].get(tw[0]) and f["cws"][tw[0]].title else ""
            L.append(f"- **{names.get(pid, '?')}**: {plural(f['per'][pid]['events'], 'event')} in {plural(len(f['per'][pid]['texts']), 'text')}.{work}")
        if not only:
            L.append("Everyone they cite is also cited by the other.")
    L += ["", "*Built directly from citation events, by rules.*"]
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------- outline from evidence

def outline_draft(db: Session, title: str, items: list[dict], claim: str = "") -> str:
    """items: dicts with stance (optional), work_id, page, excerpt, label, note, cited_work_id (optional)."""
    def line(it: dict) -> str:
        c = cite_work(it["work_id"], it.get("page_label") or it.get("page")) if it.get("work_id") else ""
        ex = it.get("excerpt", "").strip()
        if len(ex) > 160:
            ex = ex[:160].rsplit(" ", 1)[0] + "…"
        bits = [it.get("label", "").strip(), f"\u201c{ex}\u201d" if ex else "", c,
                cite_cited(it["cited_work_id"]) if it.get("cited_work_id") else "", f"*{it['note']}*" if it.get("note") else ""]
        return " ".join(b for b in bits if b)

    L = [f"# Outline: {title}", ""]
    n = 0
    if claim:
        n += 1
        L += [f"{n}. Claim: {claim}"]
    groups = [("support", "Evidence in favour"), ("weaken", "Evidence that weakens the claim"),
              ("contradict", "Evidence that contradicts the claim")]
    if any(it.get("stance") for it in items):
        for stance, head in groups:
            part = [it for it in items if it.get("stance") == stance]
            if part:
                n += 1
                L.append(f"{n}. {head}")
                L += [f"    {k}. {line(it)}" for k, it in enumerate(part, 1)]
        rest = [it for it in items if it.get("stance") not in ("support", "weaken", "contradict")]
        if rest:
            n += 1
            L.append(f"{n}. Other material")
            L += [f"    {k}. {line(it)}" for k, it in enumerate(rest, 1)]
        n += 1
        L += [f"{n}. Where the argument stands", "    1. What the supporting evidence establishes",
              "    2. What the weakening evidence requires the claim to concede", "    3. What still has to be read or checked"]
    else:  # chosen events or passages: group by the text they come from
        by: dict[str, list[dict]] = defaultdict(list)
        for it in items:
            by[it.get("group", "Selected passages")].append(it)
        for g, part in by.items():
            n += 1
            L.append(f"{n}. {g}")
            L += [f"    {k}. {line(it)}" for k, it in enumerate(part, 1)]
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------- ask about this author

def ask_author(db: Session, t: Thinker, question: str, k: int = 6) -> dict:
    hits = retrieve(db, question, [t.id], limit=k)
    terms = key_terms(question)
    for i, h in enumerate(hits, 1):
        h["n"] = i
        h["excerpt"] = best_excerpt(h["text"], terms, 360)
        h["token"] = cite_work(h["work_id"], h["printed_page"] or h["page"])
        del h["text"]
    if not hits:
        ans = f"No passage in {t.name}'s held texts matches the question's key terms."
        return {"answer": ans, "sources": [], "ai": {"method": "heuristic", "provider": "none", "model": None, "cost_usd": 0.0,
                                                      "note": "no passages found"}}

    def extractive():
        top = hits[:3]
        parts = [f"{h['excerpt']} {h['token']}" for h in top]
        return ("Closest passages in the held texts (extractive answer, no language model): " + " ".join(parts))

    listing = "\n\n".join(f"[{h['n']}] {h['title']} ({h['year']}), p. {h['printed_page'] or h['page']}: {h['excerpt']}" for h in hits)
    prompt = (f"Question about {t.name}: {question}\n\nPassages from their held texts:\n\n{listing}\n\nAnswer in 3-6 sentences using "
              "only these passages. After each claim put the passage's citation token, exactly as given in this map: "
              + "; ".join(f"[{h['n']}] = {h['token']}" for h in hits) + ". If the passages do not answer the question, say so.")
    res = ai.run(db, "memos.ask_author", WRITE_SYSTEM, prompt, bulk=False, fallback=extractive, max_tokens=700)
    return {"answer": (res.text or extractive()).strip(), "sources": hits, "ai": res.as_dict()}
