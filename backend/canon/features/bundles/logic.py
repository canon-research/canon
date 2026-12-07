"""Building, assembling and exporting reading bundles."""
from __future__ import annotations

import hashlib
import io
import json
import re
import zipfile
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ... import ai
from ...models import CitationEvent, CitedWork, Person, TextChunk, Thinker, Work
from ...names import fold
from ..projects import thinker_ids
from .models import Bundle, BundleItem

CRITIC_RE = re.compile(r"\b(critici[sz]\w*|objection\w*|objects? to|fails? to|flaw\w*|mistaken|overlook\w*|neglect\w*|"
                       r"ignores?|misread\w*|misunderstand\w*|challenge[sd]?|rejects?|refut\w*|disagree\w*)", re.I)
ACQ = ("wanted", "arrived", "being_fetched", "not_found")
SECTIONS = ["The citing text", "What the footnote cites", "Who else cites it", "Critiques", "Before and after {year}"]
ROLE_SECTION = {"citing": 1, "cited": 2, "cociting": 3, "critique": 4, "context": 5}


def jl(s, d):
    try:
        return json.loads(s) if s else d
    except ValueError:
        return d


# ---------------------------------------------------------------- items

def add_item(db: Session, b: Bundle, kind: str, ref_id: int | None = None, *, title: str = "", year=None, authors: str = "",
             role: str = "other", must: bool = False, manual: bool = False, note: str = "", acquisition: str | None = None) -> BundleItem | None:
    """Add an item unless the bundle already has it. Held works are 'arrived'; everything else starts 'wanted'."""
    q = select(BundleItem).where(BundleItem.bundle_id == b.id, BundleItem.kind == kind)
    q = q.where(BundleItem.ref_id == ref_id) if ref_id is not None else q.where(BundleItem.title == title)
    if db.scalar(q.limit(1)):
        return None
    if kind == "held_work":
        w = db.get(Work, ref_id)
        title, year, authors = w.title, w.year, w.thinker.name
    elif kind == "cited_work" and ref_id:
        cw = db.get(CitedWork, ref_id)
        p = db.get(Person, cw.person_id)
        title, year, authors = cw.title or f"Untitled work ({cw.year})", cw.year, p.name
    n = db.scalar(select(func.count()).select_from(BundleItem).where(BundleItem.bundle_id == b.id)) or 0
    it = BundleItem(bundle_id=b.id, kind=kind, ref_id=ref_id, title=title[:600], year=year, authors=authors[:400], role=role,
                    must=must, manual=manual, note=note, order=n + 1,
                    acquisition=acquisition or ("arrived" if kind == "held_work" else "wanted"))
    db.add(it)
    db.flush()
    return it


def held_match(db: Session, project_id: int, cw: CitedWork) -> Work | None:
    """A held work in the project that is this cited work (same person, matching title or year)."""
    p = db.get(Person, cw.person_id)
    t = db.scalar(select(Thinker).where(Thinker.person_id == cw.person_id, Thinker.id.in_(thinker_ids(db, project_id))))
    if not t or not p:
        return None
    ws = db.scalars(select(Work).where(Work.thinker_id == t.id)).all()
    want = set(re.findall(r"[a-z]{4,}", fold(cw.title or "")))
    best, score = None, 0.0
    for w in ws:
        have = set(re.findall(r"[a-z]{4,}", fold(w.title)))
        s = (len(want & have) / len(want) if want else 0) + (1 if cw.year and w.year == cw.year else 0)
        if s > score and (not want or len(want & have) / len(want) >= 0.5 or (cw.year and w.year == cw.year)):
            best, score = w, s
    return best


def footnote_events(db: Session, e: CitationEvent) -> list[CitationEvent]:
    """Every event that shares this note: same text, page and marker (just this one when there is no marker)."""
    if not e.marker:
        return [e]
    return list(db.scalars(select(CitationEvent).where(CitationEvent.work_id == e.work_id, CitationEvent.page == e.page,
                                                       CitationEvent.marker == e.marker, CitationEvent.location == e.location,
                                                       CitationEvent.status != "rejected")))


def populate_footnote(db: Session, b: Bundle, project_id: int):
    """Fill a footnote bundle from the corpus: the citing text, what the note cites, who else cites it, critiques, context."""
    e = db.get(CitationEvent, b.origin_ref)
    citing = db.get(Work, e.work_id)
    pids = thinker_ids(db, project_id)
    add_item(db, b, "held_work", citing.id, role="citing", must=True)
    evs = footnote_events(db, e)
    cited_ids, persons = [], set()
    cited_years = []
    for ev in evs:
        if ev.person_id:
            persons.add(ev.person_id)
        if not ev.cited_work_id:
            continue
        cw = db.get(CitedWork, ev.cited_work_id)
        cited_ids.append(cw.id)
        if cw.year:
            cited_years.append(cw.year)
        w = held_match(db, project_id, cw)
        if w:
            add_item(db, b, "held_work", w.id, role="cited", must=True)
        else:
            add_item(db, b, "cited_work", cw.id, role="cited", must=True)
    if not cited_ids and e.note_text:
        add_item(db, b, "external", None, title=e.note_text[:500], role="cited", must=True)
    # held texts by other thinkers that cite the same works
    if cited_ids:
        rows = db.execute(select(Work).join(CitationEvent, CitationEvent.work_id == Work.id)
                          .where(CitationEvent.cited_work_id.in_(cited_ids), Work.thinker_id.in_(pids),
                                 Work.thinker_id != citing.thinker_id, CitationEvent.status != "rejected")
                          .group_by(Work.id).order_by(Work.year)).scalars().all()
        for w in rows:
            add_item(db, b, "held_work", w.id, role="cociting")
    # texts that criticise them: events about those people whose snippets carry criticism cues
    if persons:
        seen = 0
        for ev, w in db.execute(select(CitationEvent, Work).join(Work, Work.id == CitationEvent.work_id)
                                .where(CitationEvent.person_id.in_(persons), Work.thinker_id.in_(pids), Work.id != citing.id,
                                       CitationEvent.status != "rejected").order_by(Work.year, CitationEvent.id)).all():
            if CRITIC_RE.search(ev.snippet or "") and seen < 8:
                if add_item(db, b, "held_work", w.id, role="critique"):
                    seen += 1
    # before and after the cited work's year: held texts nearest in time
    anchor = min(cited_years) if cited_years else (citing.year or 0)
    if anchor:
        have = {i.ref_id for i in db.scalars(select(BundleItem).where(BundleItem.bundle_id == b.id, BundleItem.kind == "held_work"))}
        near = [w for w in db.scalars(select(Work).where(Work.thinker_id.in_(pids), Work.year.is_not(None))) if w.id not in have]
        for w in sorted(near, key=lambda w: abs(w.year - anchor))[:4]:
            add_item(db, b, "held_work", w.id, role="context")
    b.name = b.name or f"Footnote {e.marker or ''} of {citing.title}"[:300]


def populate_search(db: Session, b: Bundle, project_id: int, q: str):
    from ...search import search as run_search

    res = run_search(db, q, None, None, 200, thinker_ids=thinker_ids(db, project_id))
    seen: list[int] = []
    for r in res["results"]:
        wid = r.get("work_id") or (r.get("work") or {}).get("id")
        if wid and wid not in seen:
            seen.append(wid)
    for wid in seen[:30]:
        add_item(db, b, "held_work", wid, role="other")


# ---------------------------------------------------------------- fingerprint, status, counts

def fingerprint(db: Session, b: Bundle) -> str:
    """Hash of the corpus facts a bundle rests on: its works and their event counts, its cited works and their event counts."""
    items = db.scalars(select(BundleItem).where(BundleItem.bundle_id == b.id)).all()
    parts = []
    for it in sorted(items, key=lambda i: (i.kind, i.ref_id or 0)):
        if it.kind == "held_work" and it.ref_id:
            n = db.scalar(select(func.count()).select_from(CitationEvent).where(CitationEvent.work_id == it.ref_id)) or 0
            ex = db.get(Work, it.ref_id) is not None
            parts.append(("w", it.ref_id, n, ex))
        elif it.kind == "cited_work" and it.ref_id:
            n = db.scalar(select(func.count()).select_from(CitationEvent).where(CitationEvent.cited_work_id == it.ref_id)) or 0
            parts.append(("c", it.ref_id, n))
    if b.origin == "footnote" and b.origin_ref:
        e = db.get(CitationEvent, b.origin_ref)
        if e:  # a new text citing the same works changes the bundle, even if none of its items did
            ids = [x.cited_work_id for x in footnote_events(db, e) if x.cited_work_id]
            n = db.scalar(select(func.count()).select_from(CitationEvent).where(CitationEvent.cited_work_id.in_(ids))) if ids else 0
            parts.append(("n", n))
        else:
            parts.append(("gone",))
    return hashlib.sha1(json.dumps(parts).encode()).hexdigest()


def refresh_status(db: Session, b: Bundle) -> str:
    if b.assembled_at and b.fingerprint:
        b.status = "current" if fingerprint(db, b) == b.fingerprint else "stale"
    return b.status


def acquisition_sync(db: Session, project_id: int, b: Bundle):
    """A wanted cited work that has since been added to the library arrives by itself."""
    for it in db.scalars(select(BundleItem).where(BundleItem.bundle_id == b.id, BundleItem.kind == "cited_work")):
        if it.acquisition != "arrived" and it.ref_id:
            cw = db.get(CitedWork, it.ref_id)
            if cw and held_match(db, project_id, cw):
                it.acquisition = "arrived"


def counts(db: Session, b: Bundle) -> dict:
    items = db.scalars(select(BundleItem).where(BundleItem.bundle_id == b.id)).all()
    wanted = [i for i in items if i.acquisition == "wanted"]
    return {"items": len(items), "wanted": len(wanted), "wanted_must": sum(i.must for i in wanted),
            "arrived": sum(i.acquisition == "arrived" for i in items),
            "being_fetched": sum(i.acquisition == "being_fetched" for i in items),
            "not_found": sum(i.acquisition == "not_found" for i in items), "read": sum(i.read for i in items),
            "must": sum(i.must for i in items)}


def counts_line(c: dict) -> str:
    return (f"Wanted · {c['wanted']} ({c['wanted_must']} must) · {c['arrived']} arrived · {c['being_fetched']} being fetched · "
            f"{c['not_found']} not found")


# ---------------------------------------------------------------- assemble

SYSTEM = "You organise a scholar's reading list into a short numbered outline. Answer with JSON only."


def _section_year(db: Session, b: Bundle) -> int | str:
    cy = [i.year for i in db.scalars(select(BundleItem).where(BundleItem.bundle_id == b.id, BundleItem.role == "cited")) if i.year]
    if cy:
        return min(cy)
    e = db.get(CitationEvent, b.origin_ref) if b.origin_ref else None
    w = db.get(Work, e.work_id) if e else None
    return (w.year if w and w.year else "")


def assemble(db: Session, b: Bundle, use_llm: bool = True) -> ai.AIResult:
    items = db.scalars(select(BundleItem).where(BundleItem.bundle_id == b.id).order_by(BundleItem.order, BundleItem.id)).all()
    yr = _section_year(db, b)

    def fallback():
        if b.origin == "footnote":
            titles = [s.format(year=yr).strip() for s in SECTIONS]
            titles[4] = f"Before and after {yr}" if yr else "Before and after"
            groups = [{"title": t, "items": [i.id for i in items if ROLE_SECTION.get(i.role, 5) == n + 1]}
                      for n, t in enumerate(titles)]
            extra = [i.id for i in items if i.role not in ROLE_SECTION]
        else:
            groups = [{"title": "Held texts", "items": [i.id for i in items if i.kind == "held_work"]},
                      {"title": "Still to find", "items": [i.id for i in items if i.kind != "held_work"]}]
            extra = []
        if extra:
            groups.append({"title": "Other", "items": extra})
        return {"sections": groups}

    listing = "\n".join(f"{i.id}: [{i.role}] {i.authors} - {i.title} ({i.year})" for i in items)
    prompt = (f"Reading bundle: \"{b.name}\". Group these items into 3 to 6 numbered sections in a sensible reading order, "
              f"such as the citing text first, then what it cites, who else cites it, critiques, and before/after. Return "
              f"{{\"sections\": [{{\"title\": \"...\", \"items\": [item ids]}}]}}. Use every id exactly once.\n{listing}")
    r = ai.run(db, "bundles.assemble", SYSTEM, prompt, bulk=True, as_json=True, max_tokens=1500, fallback=fallback, use_llm=use_llm)
    secs = r.data.get("sections") if isinstance(r.data, dict) else None
    valid = {i.id for i in items}
    clean, used = [], set()
    for s in secs or []:
        ids = [x for x in (s.get("items") or []) if isinstance(x, int) and x in valid and x not in used] if isinstance(s, dict) else []
        if ids:
            clean.append({"title": str(s.get("title", ""))[:120] or "Section", "items": ids})
            used.update(ids)
    if r.method == "llm" and not clean:
        r.method, r.note = "heuristic", "the model's outline was unusable; used the fixed sections"
        clean = fallback()["sections"]
    elif r.method == "llm" and valid - used:
        clean.append({"title": "Other", "items": sorted(valid - used)})
    elif r.method != "llm":
        clean = fallback()["sections"]
    fixed = r.method != "llm" and b.origin == "footnote"  # the fixed five sections keep their numbers, even when empty
    clean = [s for s in clean if s["items"] or fixed]
    by_id = {i.id: i for i in items}
    outline = []
    for n, s in enumerate(clean, 1):
        outline.append({"index": n, "title": s["title"]})
        for k, iid in enumerate(s["items"], 1):
            by_id[iid].section_index, by_id[iid].order = n, k
    b.outline = json.dumps(outline)
    b.assembled_at = datetime.now(timezone.utc)
    b.fingerprint = fingerprint(db, b)
    b.status = "current"
    return r


# ---------------------------------------------------------------- rebuild

def rebuild(db: Session, b: Bundle, project_id: int):
    """Re-run the build for a footnote or search bundle, keeping what you set (must, read, status, notes) and hand-added items."""
    old = {(i.kind, i.ref_id if i.ref_id is not None else i.title): i for i in db.scalars(
        select(BundleItem).where(BundleItem.bundle_id == b.id))}
    keep = {k: (i.must, i.read, i.acquisition, i.note, i.manual) for k, i in old.items()}
    for i in old.values():
        if not i.manual:
            db.delete(i)
    db.flush()
    if b.origin == "footnote" and b.origin_ref and db.get(CitationEvent, b.origin_ref):
        populate_footnote(db, b, project_id)
    elif b.origin == "search" and b.origin_query:
        populate_search(db, b, project_id, b.origin_query)
    for it in db.scalars(select(BundleItem).where(BundleItem.bundle_id == b.id)):
        k = (it.kind, it.ref_id if it.ref_id is not None else it.title)
        if k in keep and not keep[k][4]:
            it.must, it.read, it.acquisition, it.note = keep[k][:4]
            if it.kind == "held_work":
                it.acquisition = "arrived"
    acquisition_sync(db, project_id, b)
    db.flush()


# ---------------------------------------------------------------- export

def ordered_items(db: Session, b: Bundle) -> list[BundleItem]:
    return sorted(db.scalars(select(BundleItem).where(BundleItem.bundle_id == b.id)).all(),
                  key=lambda i: (i.section_index or 99, i.order, i.id))


def citation(i: BundleItem) -> str:
    a = f"{i.authors}. " if i.authors else ""
    return f"{a}{i.title}{f' ({i.year})' if i.year else ''}"


def to_markdown(db: Session, b: Bundle) -> str:
    outline = {s["index"]: s["title"] for s in jl(b.outline, [])}
    c = counts(db, b)
    lines = [f"# {b.name}", ""]
    if b.description:
        lines += [b.description, ""]
    lines += [f"{counts_line(c)}  ", f"Readings · {c['read']} of {c['items']} read", ""]
    cur = None
    for i in ordered_items(db, b):
        if i.section_index != cur:
            cur = i.section_index
            lines += ["", f"## {cur}. {outline.get(cur, 'Items')}" if cur else "## Not yet placed", ""]
        flags = ", ".join(x for x in ["must read" if i.must else "", i.acquisition.replace("_", " ")] if x)
        lines.append(f"- [{'x' if i.read else ' '}] {citation(i)} ({flags})" + (f" - {i.note}" if i.note else ""))
    return "\n".join(lines) + "\n"


def _bibkey(i: BundleItem) -> str:
    sur = re.sub(r"[^a-z]", "", fold(i.authors.split(",")[0])) or "anon"
    first = next((w for w in re.findall(r"[a-z]{4,}", fold(i.title))), "work")
    return f"{sur}{i.year or ''}{first}"


def to_bibtex(db: Session, b: Bundle) -> str:
    out, used = [], set()
    for i in ordered_items(db, b):
        if i.kind == "external":
            out.append(f"@misc{{{_bibkey(i)}x{i.id},\n  note = {{{i.title}}}\n}}\n")
            continue
        kind = "misc"
        if i.kind == "held_work" and i.ref_id and (w := db.get(Work, i.ref_id)):
            kind = {"book": "book", "article": "article", "chapter": "incollection", "thesis": "phdthesis"}.get(w.kind, "misc")
        key = _bibkey(i)
        if key in used:
            key += f"-{i.id}"
        used.add(key)
        fields = [f"  author = {{{i.authors}}}", f"  title = {{{i.title}}}"] + ([f"  year = {{{i.year}}}"] if i.year else [])
        out.append(f"@{kind}{{{key},\n" + ",\n".join(fields) + "\n}\n")
    return "\n".join(out)


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", fold(s)).strip("-")[:60] or "text"


def to_zip(db: Session, b: Bundle) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("reading-list.md", to_markdown(db, b))
        for i in ordered_items(db, b):
            if i.kind != "held_work" or not i.ref_id:
                continue
            w = db.get(Work, i.ref_id)
            if not w:
                continue
            pages = db.scalars(select(TextChunk).where(TextChunk.work_id == w.id).order_by(TextChunk.page)).all()
            body = "\n\n".join(f"[[page {p.printed_page or p.page}]]\n\n{p.text}" for p in pages)
            z.writestr(f"{i.section_index or 0}-{w.year or 'nd'}-{slug(w.title)}.txt",
                       f"{w.thinker.name}. {w.title} ({w.year})\n\n{body}\n")
    return buf.getvalue()
