"""Schools of thought (DESIGN.md §3.7): hierarchical schools (a DAG), members drawn from any cited person, citation
analysis over the held corpus, school-vs-school intersections, suggestions through the review queue, and growth.

Other features import:
    cone_person_ids(db, project_id, school_id, cone=True) -> list[int]
    school_list(db, project_id) -> list[dict]
"""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models import Person, Thinker, Work
from ..projects import thinker_ids
from . import suggest  # noqa: F401  (registers the queue kinds)
from .core import cone_person_ids, school_list  # noqa: F401
from .models import School, SchoolEdge, SchoolEvent, SchoolList, SchoolMember, now
from .routes import router  # noqa: F401

ORDER = 100


# ---------------------------------------------------------------- export / import

def export_project(db: Session, project_id: int) -> dict:
    from ...portable import Refs

    refs = Refs(db)
    schools = db.scalars(select(School).where(School.project_id == project_id).order_by(School.id)).all()
    name = {s.id: s.name for s in schools}
    ext = lambda dt: dt.isoformat() if dt else None  # noqa: E731
    pname = lambda pid: (db.get(Person, pid).name if db.get(Person, pid) else None)  # noqa: E731
    return {
        "schools": [{"name": s.name, "description": s.description, "color": s.color, "created_by": s.created_by,
                     "source": s.source, "created_at": ext(s.created_at)} for s in schools],
        "edges": [{"parent": name[e.parent_id], "child": name[e.child_id], "added_by": e.added_by, "source": e.source,
                   "created_at": ext(e.created_at)}
                  for e in db.scalars(select(SchoolEdge).where(SchoolEdge.project_id == project_id)) if e.parent_id in name and e.child_id in name],
        "members": [{"school": name[m.school_id], "person": refs.person(m.person_id), "person_name": pname(m.person_id),
                     "circle": m.circle, "added_by": m.added_by, "source": m.source, "note": m.note, "added_at": ext(m.added_at)}
                    for m in db.scalars(select(SchoolMember).where(SchoolMember.project_id == project_id)) if m.school_id in name],
        "events": [{"school": name[e.school_id], "kind": e.kind, "person": refs.person(e.person_id), "other": name.get(e.other_school_id),
                    "label": e.label, "by": e.by, "at": ext(e.at)}
                   for e in db.scalars(select(SchoolEvent).where(SchoolEvent.project_id == project_id).order_by(SchoolEvent.id)) if e.school_id in name],
        "lists": [{"school": name[l.school_id], "name": l.name, "kind": l.kind,
                   "items": [refs.work(i) if l.kind == "papers" else refs.thinker(i) for i in __import__("json").loads(l.items or "[]")]}
                  for l in db.scalars(select(SchoolList).where(SchoolList.project_id == project_id)) if l.school_id in name],
    }


def import_project(db: Session, project_id: int, data: dict, ctx) -> None:
    import json
    from datetime import datetime

    dt = lambda s: datetime.fromisoformat(s) if s else None  # noqa: E731
    ids: dict[str, int] = {}
    for s in data.get("schools") or []:
        row = School(project_id=project_id, name=s["name"], description=s.get("description", ""), color=s.get("color") or "#6ea8fe",
                     created_by=s.get("created_by", "human"), source=s.get("source", ""),
                     created_at=dt(s.get("created_at")) or now())
        db.add(row)
        db.flush()
        ids[s["name"]] = row.id
    for e in data.get("edges") or []:
        if e["parent"] in ids and e["child"] in ids:
            db.add(SchoolEdge(project_id=project_id, parent_id=ids[e["parent"]], child_id=ids[e["child"]], added_by=e.get("added_by", "human"),
                              source=e.get("source", ""), created_at=dt(e.get("created_at")) or now()))
    for m in data.get("members") or []:
        pid = ctx.person(m.get("person"), m.get("person_name"))
        if pid and m["school"] in ids:
            db.add(SchoolMember(project_id=project_id, school_id=ids[m["school"]], person_id=pid, circle=m.get("circle", "member"),
                                added_by=m.get("added_by", "human"), source=m.get("source", ""), note=m.get("note", ""),
                                added_at=dt(m.get("added_at")) or now()))
    for e in data.get("events") or []:
        if e["school"] in ids:
            db.add(SchoolEvent(project_id=project_id, school_id=ids[e["school"]], kind=e["kind"], person_id=ctx.person(e.get("person")) if e.get("person") else None,
                               other_school_id=ids.get(e.get("other")), label=e.get("label", ""), by=e.get("by", "human"), at=dt(e.get("at")) or now()))
    for l in data.get("lists") or []:
        if l["school"] in ids:
            conv = ctx.work if l["kind"] == "papers" else ctx.thinker
            items = [i for i in (conv(x) for x in l.get("items") or []) if i]
            db.add(SchoolList(project_id=project_id, school_id=ids[l["school"]], name=l["name"], kind=l["kind"], items=json.dumps(items)))
    db.flush()


# ---------------------------------------------------------------- demo

TREE = [  # name, description, color, members: (surname, circle), parents
    ("Historical sociology", "Large-scale, comparative and historical accounts of states, classes and markets.", "#6ea8fe",
     [("Weber", "founder"), ("Bendix", "member"), ("Moore", "member"), ("Elias", "associate"), ("Mann", "associate")], []),
    ("Substantivist economic sociology", "Markets as embedded in social relations, obligation and moral economy.", "#5fbf7f",
     [("Polanyi", "founder"), ("Granovetter", "member"), ("Zelizer", "member"), ("Vance", "member"), ("Thompson", "associate"),
      ("Tawney", "associate"), ("Bourdieu", "associate")], ["Historical sociology"]),
    ("Fiscal-military state theory", "State formation driven by war-making, taxation and fiscal capacity.", "#e0b04a",
     [("Tilly", "founder"), ("Skocpol", "member"), ("Okafor", "member"), ("Reyes", "member"), ("Hechter", "associate"),
      ("Spruyt", "associate"), ("Herbst", "associate")], ["Historical sociology", "New institutional economics"]),
    ("New institutional economics", "Institutions, property rights and transaction costs as the drivers of economic change.", "#c792ea",
     [("North", "founder"), ("Weingast", "member"), ("Thomas", "member"), ("Ostrom", "associate"), ("Hardin", "associate")], []),
    ("Political Marxism and the transition debate", "Class relations of property, not trade or demography, explain the transition to capitalism.", "#e06c6c",
     [("Marx", "founder"), ("Dobb", "member"), ("Hilton", "member"), ("Thornfield", "member"), ("Wood", "member"),
      ("Sweezy", "associate"), ("Anderson", "associate"), ("Kautsky", "associate")], []),
    ("World-systems analysis", "Capitalism as a single, unequal world economy over the long run.", "#4fd1c5",
     [("Wallerstein", "founder"), ("Arrighi", "member"), ("Braudel", "member")], []),
]


def seed_demo(db: Session, project_id: int) -> None:
    """A small school DAG over the sample corpus, with history spread over the past year and a few pending proposals."""
    from ..projects import Project
    from . import core

    if db.scalar(select(School.id).where(School.project_id == project_id).limit(1)):
        return
    base = now() - timedelta(days=300)

    def person(sur: str):
        return db.scalar(select(Person).where(Person.surname == sur).order_by(Person.id).limit(1))

    ids: dict[str, int] = {}
    day = 0
    for name, desc, color, members, _ in TREE:
        s = core.create_school(db, project_id, name, desc, color, source="sample school", at=base + timedelta(days=day))
        ids[name] = s.id
        for i, (sur, circle) in enumerate(members):
            p = person(sur)
            if p:
                core.add_member(db, project_id, s.id, p.id, circle, source="sample school", at=base + timedelta(days=day + 3 + i * 17))
        day += 11
    for name, parents in [(t[0], t[4]) for t in TREE]:
        for par in parents:
            core.add_edge(db, project_id, ids[par], ids[name], source="sample school", at=base + timedelta(days=60))
    # one member left a school: shows in the history
    p = person("Hardin")
    if p:
        core.remove_member(db, project_id, ids["New institutional economics"], p.id)
        db.flush()
        ev = db.scalar(select(SchoolEvent).where(SchoolEvent.kind == "member_removed").order_by(SchoolEvent.id.desc()).limit(1))
        if ev:
            ev.at = now() - timedelta(days=40)
        core.add_member(db, project_id, ids["New institutional economics"], p.id, "associate", source="sample school", at=now() - timedelta(days=12))
    project = db.get(Project, project_id)
    for sid in (ids["Fiscal-military state theory"], ids["Political Marxism and the transition debate"], ids["Substantivist economic sociology"]):
        suggest.suggest_members(db, project, sid, use_ai=False, limit=4)
    suggest.extend_tree(db, project, ids["Historical sociology"], use_ai=False)
    suggest.discover_school(db, project, "moral economy", use_ai=False, limit=5)
    db.flush()


def static_paths(db: Session, project_id: int) -> list[str]:
    rows = school_list(db, project_id)
    paths = ["/schools", "/schools/status"]
    ids = [r["id"] for r in rows]
    for i in ids:
        paths += [f"/schools/{i}", f"/schools/{i}/lists", f"/schools/{i}/suggest-members", f"/schools/{i}/cross"]
        for cone in ("true", "false"):
            paths += [f"/schools/{i}/members?cone={cone}", f"/schools/{i}/citations?cone={cone}", f"/schools/{i}/growth?cone={cone}"]
        paths += [f"/schools/{i}/cross?other={j}" for j in ids if j != i]
    for a in ids:
        for b in ids:
            if a < b:
                paths += [f"/schools/compare?ids={a},{b}&cone=true", f"/schools/compare?ids={a},{b}&cone=false"]
    for t in thinker_ids(db, project_id):
        paths.append(f"/schools/thinker/{t}?cone=true")
    return paths
