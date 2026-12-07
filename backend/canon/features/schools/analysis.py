"""Citation analysis of schools over the held corpus. Held works by the project's thinkers are the "papers"; a
citation event is one act of citing a person in one of them (rejected events and self-citations are left out)."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models import CitationEvent, CitedWork, Person, Thinker, Work
from ..projects import thinker_ids
from .core import cone_person_ids, get_school
from .models import SchoolMember


@dataclass
class Ev:
    person_id: int
    work_id: int
    cited_work_id: int | None
    page: int


class Corpus:
    """The project's held texts and their citation events, loaded once per request."""

    def __init__(self, db: Session, project_id: int, person_ids=None):
        self.db = db
        tids = thinker_ids(db, project_id)
        self.thinkers = {t.id: t for t in db.scalars(select(Thinker).where(Thinker.id.in_(tids)))} if tids else {}
        self.works = {w.id: w for w in db.scalars(select(Work).where(Work.thinker_id.in_(tids)))} if tids else {}
        self.events: list[Ev] = []
        wids = list(self.works)
        for i in range(0, len(wids), 400):
            q = select(CitationEvent.person_id, CitationEvent.work_id, CitationEvent.cited_work_id, CitationEvent.page).where(
                CitationEvent.work_id.in_(wids[i:i + 400]), CitationEvent.person_id.is_not(None), CitationEvent.status != "rejected")
            for pid, wid, cw, page in db.execute(q):
                if person_ids is not None and pid not in person_ids:
                    continue
                if self.thinkers[self.works[wid].thinker_id].person_id == pid:
                    continue  # self-citation
                self.events.append(Ev(pid, wid, cw, page))
        self._names: dict[int, str] = {}
        self._cw: dict[int, CitedWork] = {}

    def name(self, pid: int) -> str:
        if pid not in self._names:
            p = self.db.get(Person, pid)
            self._names[pid] = p.name if p else f"person {pid}"
        return self._names[pid]

    def cited_work(self, cid: int | None) -> dict | None:
        if not cid:
            return None
        if cid not in self._cw:
            self._cw[cid] = self.db.get(CitedWork, cid)
        c = self._cw[cid]
        return {"id": c.id, "title": c.title, "year": c.year} if c else None

    def work_info(self, wid: int) -> dict:
        w = self.works[wid]
        return {"work_id": wid, "title": w.title, "year": w.year, "thinker_id": w.thinker_id,
                "thinker": self.thinkers[w.thinker_id].name}


def _member_rows(db: Session, project_id: int, school_id: int, cone: bool) -> dict[int, dict]:
    """person_id -> {circle, schools: [names]} over the cone, the strongest circle winning."""
    from .core import cone_ids
    from .models import School

    ids = cone_ids(db, project_id, school_id, cone)
    names = {s.id: s.name for s in db.scalars(select(School).where(School.id.in_(ids)))}
    rank = {"founder": 0, "member": 1, "associate": 2}
    out: dict[int, dict] = {}
    for m in db.scalars(select(SchoolMember).where(SchoolMember.school_id.in_(ids))):
        r = out.setdefault(m.person_id, {"circle": m.circle, "schools": []})
        if rank[m.circle] < rank[r["circle"]]:
            r["circle"] = m.circle
        r["schools"].append(names[m.school_id])
    return out


def school_citations(db: Session, project_id: int, school_id: int, cone: bool = True) -> dict:
    s = get_school(db, project_id, school_id)
    members = _member_rows(db, project_id, school_id, cone)
    corpus = Corpus(db, project_id, set(members))
    by_work: dict[int, list[Ev]] = defaultdict(list)
    by_person: dict[int, list[Ev]] = defaultdict(list)
    for e in corpus.events:
        by_work[e.work_id].append(e)
        by_person[e.person_id].append(e)

    papers = []
    for wid, evs in by_work.items():
        people = sorted({e.person_id for e in evs}, key=lambda p: -sum(1 for e in evs if e.person_id == p))
        papers.append({**corpus.work_info(wid), "events": len(evs), "members_cited": len(people),
                       "works_cited": len({e.cited_work_id for e in evs if e.cited_work_id}),
                       "members": [{"person_id": p, "name": corpus.name(p), "events": sum(1 for e in evs if e.person_id == p)} for p in people]})
    papers.sort(key=lambda r: (-r["members_cited"], -r["events"], r["title"]))

    totals: dict[int, int] = defaultdict(int)  # all person-resolved events per thinker, for the share
    for e in Corpus(db, project_id).events:
        totals[corpus.works[e.work_id].thinker_id] += 1
    authors = []
    for tid, t in corpus.thinkers.items():
        evs = [e for w, es in by_work.items() if corpus.works[w].thinker_id == tid for e in es]
        if not evs:
            continue
        authors.append({"thinker_id": tid, "name": t.name, "events": len(evs),
                        "texts_citing": len({e.work_id for e in evs}), "members_cited": len({e.person_id for e in evs}),
                        "share": round(len(evs) / totals[tid], 4) if totals[tid] else 0.0})
    authors.sort(key=lambda r: (-r["events"], r["name"]))

    roster = []
    for pid, info in members.items():
        evs = by_person.get(pid, [])
        roster.append({"person_id": pid, "name": corpus.name(pid), "circle": info["circle"], "events": len(evs),
                       "texts_citing": len({e.work_id for e in evs})})
    roster.sort(key=lambda r: (-r["events"], r["name"]))

    years = sorted({corpus.works[e.work_id].year for e in corpus.events if corpus.works[e.work_id].year})
    by_year = [{"year": y, "events": sum(1 for e in corpus.events if corpus.works[e.work_id].year == y)} for y in years]
    top = [r["person_id"] for r in roster[:6] if r["events"]]
    member_years = [{"person_id": p, "name": corpus.name(p), "series": [
        {"year": y, "events": sum(1 for e in by_person[p] if corpus.works[e.work_id].year == y)} for y in years]} for p in top]
    return {"school": {"id": s.id, "name": s.name}, "cone": cone, "members": roster, "papers": papers, "authors": authors,
            "by_year": by_year, "member_years": member_years, "total_events": len(corpus.events)}


# ---------------------------------------------------------------- school vs school

def balance(counts: list[int]) -> float:
    """100 when every school is cited equally often in a text, towards 0 as one dominates (min / max, in percent)."""
    return round(100 * min(counts) / max(counts), 1) if counts and max(counts) else 0.0


def compare_schools(db: Session, project_id: int, ids: list[int], cone: bool = True, min_schools: int | None = None) -> dict:
    """Texts citing two or more schools, with Balance % and exactly which members and works each text cites."""
    ids = list(dict.fromkeys(ids))
    if len(ids) < 2:
        raise ValueError("pick at least two schools")
    schools = [get_school(db, project_id, i) for i in ids]
    members = {i: _member_rows(db, project_id, i, cone) for i in ids}
    corpus = Corpus(db, project_id, set().union(*[set(m) for m in members.values()]))
    need = min_schools or len(ids)
    per_work: dict[int, dict[int, list[Ev]]] = defaultdict(lambda: defaultdict(list))
    for e in corpus.events:
        for i in ids:
            if e.person_id in members[i]:
                per_work[e.work_id][i].append(e)
    rows = []
    for wid, per in per_work.items():
        if len(per) < need:
            continue
        cards = []
        for i in ids:
            evs = per.get(i, [])
            ppl = []
            for pid in sorted({e.person_id for e in evs}, key=lambda p: (-sum(1 for e in evs if e.person_id == p), corpus.name(p))):
                mine = [e for e in evs if e.person_id == pid]
                cws: dict[int | None, int] = defaultdict(int)
                for e in mine:
                    cws[e.cited_work_id] += 1
                ppl.append({"person_id": pid, "name": corpus.name(pid), "events": len(mine),
                            "works": [{**(corpus.cited_work(c) or {"id": None, "title": "(work not resolved)", "year": None}), "events": n}
                                      for c, n in sorted(cws.items(), key=lambda kv: -kv[1])]})
            cards.append({"school_id": i, "name": next(s.name for s in schools if s.id == i), "events": len(evs),
                          "members_cited": len(ppl), "people": ppl})
        counts = [c["events"] for c in cards]
        rows.append({**corpus.work_info(wid), "balance": balance(counts), "events": sum(counts), "schools": cards})
    rows.sort(key=lambda r: (-r["balance"], -r["events"], r["title"]))
    shared = sorted(set.intersection(*[set(m) for m in members.values()]))
    return {"schools": [{"id": s.id, "name": s.name, "color": s.color, "members": len(members[s.id])} for s in schools],
            "cone": cone, "min_schools": need, "rows": rows,
            "shared_members": [{"person_id": p, "name": corpus.name(p)} for p in shared],
            "note": "Balance = fewest citations to a school divided by most, within one text (100% = cited equally)."}


# ---------------------------------------------------------------- cross-entity

def cross_entity(db: Session, project_id: int, school_id: int, other_id: int | None = None) -> dict:
    """Persons cited by the held texts of a school's members (members who are thinkers we hold), and, with a second
    school, the persons both schools' own texts cite."""
    def side(sid: int):
        pids = set(cone_person_ids(db, project_id, sid, True))
        held = {t.person_id: t for t in db.scalars(select(Thinker).where(Thinker.person_id.in_(pids)))} if pids else {}
        tids = set(thinker_ids(db, project_id))
        held = {p: t for p, t in held.items() if t.id in tids}
        corpus = Corpus(db, project_id)
        cited: dict[int, dict] = {}
        for e in corpus.events:
            t = corpus.thinkers[corpus.works[e.work_id].thinker_id]
            if t.person_id in held:
                c = cited.setdefault(e.person_id, {"events": 0, "by": defaultdict(int)})
                c["events"] += 1
                c["by"][t.name] += 1
        return held, cited, corpus

    s = get_school(db, project_id, school_id)
    held, cited, corpus = side(school_id)
    out = {"school": {"id": s.id, "name": s.name}, "thinkers": sorted(t.name for t in held.values())}
    if other_id is None:
        out["cited"] = [{"person_id": p, "name": corpus.name(p), "events": c["events"], "by": dict(c["by"])}
                        for p, c in sorted(cited.items(), key=lambda kv: -kv[1]["events"])][:40]
        return out
    o = get_school(db, project_id, other_id)
    held2, cited2, _ = side(other_id)
    shared = sorted(set(cited) & set(cited2), key=lambda p: -(cited[p]["events"] + cited2[p]["events"]))
    out["other"] = {"id": o.id, "name": o.name}
    out["other_thinkers"] = sorted(t.name for t in held2.values())
    out["shared"] = [{"person_id": p, "name": corpus.name(p), "events": cited[p]["events"], "other_events": cited2[p]["events"],
                      "by": dict(cited[p]["by"]), "other_by": dict(cited2[p]["by"])} for p in shared][:60]
    return out


# ---------------------------------------------------------------- a thinker against every school

def thinker_vs_schools(db: Session, project_id: int, thinker_id: int, cone: bool = True) -> dict:
    from ..projects import Project  # noqa: F401
    from .core import school_list

    t = db.get(Thinker, thinker_id)
    if not t or thinker_id not in thinker_ids(db, project_id):
        from fastapi import HTTPException
        raise HTTPException(404, "thinker not found in this project")
    corpus = Corpus(db, project_id)
    mine = [e for e in corpus.events if corpus.works[e.work_id].thinker_id == thinker_id]
    total = len(mine)
    rows = []
    for sc in school_list(db, project_id):
        members = set(cone_person_ids(db, project_id, sc["id"], cone))
        evs = [e for e in mine if e.person_id in members]
        by_p: dict[int, int] = defaultdict(int)
        for e in evs:
            by_p[e.person_id] += 1
        rows.append({"school_id": sc["id"], "name": sc["name"], "color": sc["color"], "members": len(members),
                     "events": len(evs), "members_cited": len(by_p), "texts_citing": len({e.work_id for e in evs}),
                     "share": round(len(evs) / total, 4) if total else 0.0,
                     "top": [{"person_id": p, "name": corpus.name(p), "events": n}
                             for p, n in sorted(by_p.items(), key=lambda kv: -kv[1])[:5]]})
    rows.sort(key=lambda r: (-r["events"], r["name"]))
    return {"thinker": {"id": t.id, "name": t.name}, "cone": cone, "total_events": total, "texts": len({e.work_id for e in mine}),
            "rows": rows, "note": "Share = events citing the school's members divided by all of this thinker's person-resolved citation events."}


def growth(db: Session, project_id: int, school_id: int, cone: bool = True) -> dict:
    from .models import SchoolEvent

    s = get_school(db, project_id, school_id)
    evs = db.scalars(select(SchoolEvent).where(SchoolEvent.project_id == project_id, SchoolEvent.school_id == school_id)
                     .order_by(SchoolEvent.at, SchoolEvent.id)).all()
    names = {p.id: p.name for p in db.scalars(select(Person).where(Person.id.in_([e.person_id for e in evs if e.person_id])))} if evs else {}
    cur = {m.person_id: m for m in db.scalars(select(SchoolMember).where(SchoolMember.school_id == school_id))}
    events = [{"kind": e.kind, "at": e.at.isoformat(), "person_id": e.person_id, "person": names.get(e.person_id),
               "label": e.label, "by": e.by} for e in evs]
    count, series = 0, []
    for e in evs:
        if e.kind in ("member_added", "member_removed"):
            count += 1 if e.kind == "member_added" else -1
            series.append({"at": e.at.isoformat(), "members": count})
    cites = school_citations(db, project_id, school_id, cone)
    return {"school": {"id": s.id, "name": s.name}, "cone": cone, "events": events, "members_over_time": series,
            "current_members": [{"person_id": p, "name": names.get(p) or cites_name(db, p), "circle": m.circle,
                                 "added_at": m.added_at.isoformat()} for p, m in cur.items()],
            "citations_by_year": cites["by_year"], "member_years": cites["member_years"]}


def cites_name(db: Session, pid: int) -> str:
    p = db.get(Person, pid)
    return p.name if p else str(pid)
