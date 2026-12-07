"""The triage computation: rank papers by how many works of a chosen set of entities they cite.

Entities are persons (thinkers are persons), schools (their cone of persons, from the optional schools feature) or
topics (paper collections: a work counts when its title matches a collection member). A paper is any held text of
a thinker in the install, plus any harvested outside paper. Nothing here touches the network.
"""
from __future__ import annotations

import math
import time
from collections import defaultdict
from dataclasses import dataclass, field

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...models import CitationEvent, CitedWork, Person, Thinker, Work
from ...names import compatible, first_given, fold, parse_name
from .models import CollectionPaper, ExternalPaper, KnownWork, PaperCollection, PaperCite
from .util import loads, make_ref, norm_title, paper_meta, parse_ref

CAP = 20_000
KINDS = ("person", "thinker", "school", "topic")


@dataclass
class Entity:
    kind: str
    id: int
    label: str
    seed: bool = False
    person_ids: set[int] = field(default_factory=set)
    titles: set[str] | None = None  # topics: normalised titles of the collection's papers
    cone: bool = True

    @property
    def key(self) -> str:
        return f"{self.kind}:{self.id}"

    def spec(self) -> dict:
        d = {"kind": self.kind, "id": self.id, "label": self.label}
        if self.kind == "school":
            d["cone"] = self.cone
        return d


def schools_cone(db: Session, project_id: int, school_id: int, cone: bool) -> list[int]:
    try:
        from canon.features.schools import cone_person_ids  # built in parallel; optional
    except ImportError:
        raise HTTPException(400, "schools are not available in this install")
    return list(cone_person_ids(db, project_id, school_id, cone=cone))


def resolve_entities(db: Session, project_id: int, specs: list[dict]) -> list[Entity]:
    out: list[Entity] = []
    for i, s in enumerate(specs):
        kind, eid = s.get("kind"), s.get("id")
        if kind not in KINDS or not isinstance(eid, int):
            raise HTTPException(400, "each entity needs a kind (person, school or topic) and an id")
        if kind == "thinker":
            t = db.get(Thinker, eid)
            if not t:
                raise HTTPException(404, "thinker not found")
            kind, eid = "person", t.person_id
        if kind == "person":
            p = db.get(Person, eid)
            if not p:
                raise HTTPException(404, "person not found")
            e = Entity("person", eid, p.name, person_ids={eid})
        elif kind == "school":
            cone = bool(s.get("cone", True))
            label = s.get("label")
            try:
                from canon.features.schools.models import School

                sch = db.get(School, eid)
                if not sch or sch.project_id != project_id:
                    raise HTTPException(404, "school not found")
                label = label or sch.name
            except ImportError:
                pass
            e = Entity("school", eid, label or f"School {eid}", person_ids=set(schools_cone(db, project_id, eid, cone)),
                       cone=cone)
        else:
            c = db.get(PaperCollection, eid)
            if not c or c.project_id != project_id:
                raise HTTPException(404, "collection not found")
            titles = {norm_title(t) for t in db.scalars(select(CollectionPaper.title).where(CollectionPaper.collection_id == eid))}
            e = Entity("topic", eid, c.name, titles={t for t in titles if t})
        e.seed = i == 0
        if any(x.key == e.key for x in out):
            raise HTTPException(400, f"{e.label} is listed twice")
        out.append(e)
    if not out:
        raise HTTPException(400, "pick at least one entity")
    return out


class Matcher:
    """Which entities a cited work (person + title) belongs to."""

    def __init__(self, entities: list[Entity]):
        self.by_person: dict[int, list[int]] = defaultdict(list)
        self.topics: list[tuple[int, set[str]]] = []
        for i, e in enumerate(entities):
            for pid in e.person_ids:
                self.by_person[pid].append(i)
            if e.titles is not None:
                self.topics.append((i, e.titles))
        self.person_ids = set(self.by_person)
        self.all_persons = bool(self.topics)

    def match(self, pid: int, wkey: str) -> list[int]:
        hits = list(self.by_person.get(pid, ()))
        hits += [i for i, ts in self.topics if wkey in ts and i not in hits]
        return hits


Rec = tuple  # (ref, author_person_id|None, person_id, wkey, title, year, n)


def iter_records(db: Session, matcher: Matcher, work_id: int | None = None, paper_id: int | None = None,
                 held: bool = True, external: bool = True):
    """Every (paper, cited person, cited work) fact relevant to the matcher; optionally for one paper only."""
    pf = None if matcher.all_persons else matcher.person_ids
    if held and paper_id is None:
        q = (select(CitationEvent.work_id, Thinker.person_id, CitationEvent.person_id, CitationEvent.cited_work_id,
                    func.count())
             .join(Work, Work.id == CitationEvent.work_id).join(Thinker, Thinker.id == Work.thinker_id)
             .where(CitationEvent.status != "rejected", CitationEvent.person_id.is_not(None))
             .group_by(CitationEvent.work_id, Thinker.person_id, CitationEvent.person_id, CitationEvent.cited_work_id))
        if pf is not None:
            q = q.where(CitationEvent.person_id.in_(pf))
        if work_id is not None:
            q = q.where(CitationEvent.work_id == work_id)
        rows = db.execute(q).all()
        cws = {c.id: c for c in db.scalars(select(CitedWork).where(CitedWork.id.in_({r[3] for r in rows if r[3]})))} if rows else {}
        for wid, author, pid, cwid, n in rows:
            cw = cws.get(cwid)
            title = (cw.title if cw and cw.title else "")
            wkey = (norm_title(cw.title) or cw.key) if cw else ""
            yield make_ref(True, wid), author, pid, wkey, title or "(work not identified)", cw.year if cw else None, n
    if external and work_id is None:
        q = (select(PaperCite.paper_id, KnownWork.person_id, KnownWork.norm_title, KnownWork.title, KnownWork.year)
             .join(KnownWork, KnownWork.id == PaperCite.known_work_id))
        if pf is not None:
            q = q.where(KnownWork.person_id.in_(pf))
        if paper_id is not None:
            q = q.where(PaperCite.paper_id == paper_id)
        for ppid, pid, nt, title, year in db.execute(q):
            yield make_ref(False, ppid), None, pid, nt, title, year, 1


def _author_keys(authors: list[str]) -> set[tuple[str, str]]:
    out = set()
    for a in authors:
        pn = parse_name(a)
        if pn:
            out.add((fold(pn[0]), first_given(pn[1])))
    return out


def balance(counts: list[int]) -> float:
    """Normalised entropy of how a paper's cited works spread over the entities: 1.0 = perfectly even."""
    n, tot = len(counts), sum(counts)
    if tot == 0:
        return 0.0
    if n < 2:
        return 1.0
    h = -sum(c / tot * math.log(c / tot) for c in counts if c)
    return h / math.log(n)


def _drop_self_cites(db: Session, acc: dict):
    """An outside paper written by a person does not count as citing that same person."""
    ext = {parse_ref(r)[1]: r for r in acc if r[0] == "x"}
    if not ext:
        return
    pids = {pid for r in ext.values() for d in acc[r].values() for pid, _ in d}
    pinfo = {p.id: (fold(p.surname), first_given(p.given)) for p in db.scalars(select(Person).where(Person.id.in_(pids)))}
    ids = list(ext)
    for i in range(0, len(ids), 500):
        for xid, authors in db.execute(select(ExternalPaper.id, ExternalPaper.authors).where(ExternalPaper.id.in_(ids[i:i + 500]))):
            ak = _author_keys(loads(authors, []))
            for d in acc[ext[xid]].values():
                for k in [k for k in d if k[0] in pinfo and any(sf == pinfo[k[0]][0] and compatible(fg, pinfo[k[0]][1])
                                                                for sf, fg in ak)]:
                    del d[k]


def compute(db: Session, project_id: int, entities: list[Entity], min_entities: int = 2, mode: str = "all") -> dict:
    """Ranked papers for the entities. mode "strict" keeps only papers citing every entity ("cite all of them")."""
    n = len(entities)
    min_entities = max(1, min(min_entities, n))
    matcher = Matcher(entities)
    # paper -> entity index -> {(pid, wkey): cites}
    acc: dict[str, dict[int, dict[tuple, int]]] = defaultdict(lambda: defaultdict(dict))
    for ref, author, pid, wkey, _title, _year, cnt in iter_records(db, matcher):
        if author is not None and author == pid:
            continue  # a thinker's own text does not count as citing themselves
        for i in matcher.match(pid, wkey):
            d = acc[ref][i]
            d[(pid, wkey)] = d.get((pid, wkey), 0) + cnt
    _drop_self_cites(db, acc)
    rows = []
    for ref, per in acc.items():
        w = [len(per.get(i, ())) for i in range(n)]
        c = [sum(per.get(i, {}).values()) for i in range(n)]
        breadth = sum(1 for x in w if x)
        if breadth < min_entities or (mode == "strict" and breadth < n):
            continue
        thinkers = len({pid for per_i in per.values() for pid, _ in per_i})
        rows.append({"ref": ref, "w": w, "c": c, "breadth": breadth, "balance": round(100 * balance(w)),
                     "minw": min(w), "thinkers": thinkers, "works": sum(w), "cites": sum(c)})
    rows.sort(key=lambda r: (-r["breadth"], -r["minw"], -r["balance"], -r["works"], -r["cites"], r["ref"]))
    total = len(rows)
    hist: dict[int, int] = defaultdict(int)
    for r in rows:
        hist[r["breadth"]] += 1
    kept = rows[:CAP]
    meta = paper_meta(db, [r["ref"] for r in kept])
    papers = []
    for r in kept:
        m = meta.get(r["ref"])
        if not m:
            continue
        r.update({k: m[k] for k in ("title", "authors", "year", "venue", "doi", "language", "in_db")})
        if m["in_db"]:
            r["thinker_id"] = m["thinker_id"]
        papers.append(r)
    return {"entities": [{**e.spec(), "seed": e.seed, "persons": len(e.person_ids)} for e in entities],
            "papers": papers, "total": total, "capped": total > CAP, "cap": CAP,
            "histogram": [{"breadth": b, "papers": hist[b]} for b in sorted(hist, reverse=True)],
            "held_papers": sum(1 for r in papers if r["in_db"]), "n": n}


def evidence(db: Session, project_id: int, params: dict, ref: str) -> dict:
    """The exact works a paper cites, listed per entity (the human-checkable basis of a row)."""
    entities = resolve_entities(db, project_id, params["entities"])
    matcher = Matcher(entities)
    p = parse_ref(ref)
    if not p:
        raise HTTPException(404, "paper not found")
    held, pid_ = p
    per: dict[int, dict[tuple, dict]] = defaultdict(dict)
    for _r, author, pid, wkey, title, year, cnt in iter_records(db, matcher, work_id=pid_ if held else None,
                                                                 paper_id=None if held else pid_,
                                                                 held=held, external=not held):
        if author is not None and author == pid:
            continue
        for i in matcher.match(pid, wkey):
            d = per[i].setdefault((pid, wkey), {"person_id": pid, "title": title, "year": year, "cites": 0})
            d["cites"] += cnt
    _drop_self_cites(db, {ref: per})
    names = {x.id: x.name for x in db.scalars(select(Person).where(Person.id.in_({k[0] for d in per.values() for k in d})))} if per else {}
    cards = []
    for i, e in enumerate(entities):
        works = sorted(({**v, "person": names.get(v["person_id"], "")} for v in per.get(i, {}).values()),
                       key=lambda v: (v["person"], v["year"] or 0, v["title"]))
        cards.append({"entity": e.key, "label": e.label, "works": works})
    meta = paper_meta(db, [ref]).get(ref)
    if not meta:
        raise HTTPException(404, "paper not found")
    return {"ref": ref, "title": meta["title"], "cards": cards}


def run_params(entities: list[Entity], min_entities: int, mode: str) -> dict:
    return {"entities": [e.spec() for e in entities], "min_entities": min_entities, "mode": mode}


def timed_compute(db: Session, project_id: int, params: dict) -> tuple[dict, int, list[Entity]]:
    entities = resolve_entities(db, project_id, params["entities"])
    t0 = time.perf_counter()
    res = compute(db, project_id, entities, int(params.get("min_entities", 2)), params.get("mode", "all"))
    return res, int((time.perf_counter() - t0) * 1000), entities
