"""School trees: create, edit, DAG rules, cones, history. Every change writes a SchoolEvent."""
from __future__ import annotations

from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ...models import Person
from ..projects import COLORS
from .models import CIRCLES, School, SchoolEdge, SchoolEvent, SchoolList, SchoolMember, now


def get_school(db: Session, project_id: int, school_id: int) -> School:
    s = db.get(School, school_id)
    if not s or s.project_id != project_id:
        raise HTTPException(404, "school not found in this project")
    return s


def _log(db: Session, project_id: int, school_id: int, kind: str, *, person_id=None, other=None, label="", by="human", at=None):
    db.add(SchoolEvent(project_id=project_id, school_id=school_id, kind=kind, person_id=person_id,
                       other_school_id=other, label=label[:300], by=by, at=at or now()))


# ---------------------------------------------------------------- graph

def _children_map(db: Session, project_id: int) -> dict[int, list[int]]:
    m: dict[int, list[int]] = {}
    for p, c in db.execute(select(SchoolEdge.parent_id, SchoolEdge.child_id).where(SchoolEdge.project_id == project_id)):
        m.setdefault(p, []).append(c)
    return m


def descendants(db: Session, project_id: int, school_id: int) -> set[int]:
    kids, seen, stack = _children_map(db, project_id), set(), [school_id]
    while stack:
        for c in kids.get(stack.pop(), []):
            if c not in seen:
                seen.add(c)
                stack.append(c)
    return seen


def ancestors(db: Session, project_id: int, school_id: int) -> set[int]:
    parents: dict[int, list[int]] = {}
    for p, c in db.execute(select(SchoolEdge.parent_id, SchoolEdge.child_id).where(SchoolEdge.project_id == project_id)):
        parents.setdefault(c, []).append(p)
    seen, stack = set(), [school_id]
    while stack:
        for p in parents.get(stack.pop(), []):
            if p not in seen:
                seen.add(p)
                stack.append(p)
    return seen


def cone_ids(db: Session, project_id: int, school_id: int, cone: bool = True) -> set[int]:
    """School ids in the cone: the school itself and, if `cone`, all its descendants."""
    return {school_id} | (descendants(db, project_id, school_id) if cone else set())


def cone_person_ids(db: Session, project_id: int, school_id: int, cone: bool = True) -> list[int]:
    """Members of the school and, if `cone`, of all its descendants, each person once."""
    ids = cone_ids(db, project_id, school_id, cone)
    return sorted(set(db.scalars(select(SchoolMember.person_id).where(
        SchoolMember.project_id == project_id, SchoolMember.school_id.in_(ids)))))


def school_list(db: Session, project_id: int) -> list[dict]:
    """Every school in the project: id, name, parent ids, member count (plus children, colour, cone size)."""
    schools = db.scalars(select(School).where(School.project_id == project_id).order_by(School.name)).all()
    parents: dict[int, list[int]] = {s.id: [] for s in schools}
    kids: dict[int, list[int]] = {s.id: [] for s in schools}
    for p, c in db.execute(select(SchoolEdge.parent_id, SchoolEdge.child_id).where(SchoolEdge.project_id == project_id)):
        if p in kids and c in parents:
            parents[c].append(p)
            kids[p].append(c)
    counts = dict(db.execute(select(SchoolMember.school_id, func.count()).where(SchoolMember.project_id == project_id)
                             .group_by(SchoolMember.school_id)).all())
    members: dict[int, set[int]] = {}
    for sid, pid in db.execute(select(SchoolMember.school_id, SchoolMember.person_id).where(SchoolMember.project_id == project_id)):
        members.setdefault(sid, set()).add(pid)

    def cone_size(sid: int) -> int:
        seen, stack, people = {sid}, [sid], set(members.get(sid, ()))
        while stack:
            for c in kids.get(stack.pop(), []):
                if c not in seen:
                    seen.add(c)
                    stack.append(c)
                    people |= members.get(c, set())
        return len(people)

    return [{"id": s.id, "name": s.name, "description": s.description, "color": s.color, "created_by": s.created_by,
             "parent_ids": sorted(parents[s.id]), "child_ids": sorted(kids[s.id]), "member_count": counts.get(s.id, 0),
             "cone_count": cone_size(s.id)} for s in schools]


# ---------------------------------------------------------------- schools

def create_school(db: Session, project_id: int, name: str, description: str = "", color: str | None = None, *,
                  by: str = "human", source: str = "", at: datetime | None = None) -> School:
    name = (name or "").strip()
    if not name:
        raise HTTPException(400, "a school needs a name")
    if db.scalar(select(School.id).where(School.project_id == project_id, func.lower(School.name) == name.lower())):
        raise HTTPException(409, f"a school called “{name}” already exists in this project")
    n = db.scalar(select(func.count()).select_from(School).where(School.project_id == project_id)) or 0
    s = School(project_id=project_id, name=name[:200], description=description, color=color or COLORS[n % len(COLORS)],
               created_by=by, source=source[:200], created_at=at or now(), updated_at=at or now())
    db.add(s)
    db.flush()
    _log(db, project_id, s.id, "school_created", label=s.name, by=by, at=at)
    return s


def rename_school(db: Session, project_id: int, s: School, name: str, by="human"):
    name = name.strip()
    if not name or name == s.name:
        return
    if db.scalar(select(School.id).where(School.project_id == project_id, func.lower(School.name) == name.lower(),
                                         School.id != s.id)):
        raise HTTPException(409, f"a school called “{name}” already exists in this project")
    _log(db, project_id, s.id, "renamed", label=f"{s.name} -> {name}", by=by)
    s.name = name[:200]


def delete_school(db: Session, project_id: int, school_id: int):
    s = get_school(db, project_id, school_id)
    for model in (SchoolEdge,):
        db.execute(delete(model).where(model.project_id == project_id,
                                       (model.parent_id == school_id) | (model.child_id == school_id)))
    db.execute(delete(SchoolMember).where(SchoolMember.school_id == school_id))
    db.execute(delete(SchoolEvent).where(SchoolEvent.school_id == school_id))
    db.execute(delete(SchoolList).where(SchoolList.school_id == school_id))
    db.delete(s)
    db.flush()


# ---------------------------------------------------------------- edges

def add_edge(db: Session, project_id: int, parent_id: int, child_id: int, *, by="human", source="", at=None) -> bool:
    """Make `child` a sub-school of `parent`. Returns False if the edge already exists; raises 400 on a cycle."""
    parent, child = get_school(db, project_id, parent_id), get_school(db, project_id, child_id)
    if parent_id == child_id:
        raise HTTPException(400, "a school can't be its own parent")
    if db.scalar(select(SchoolEdge.id).where(SchoolEdge.parent_id == parent_id, SchoolEdge.child_id == child_id)):
        return False
    if parent_id in descendants(db, project_id, child_id):
        raise HTTPException(400, f"that would make a cycle: “{parent.name}” is already below “{child.name}”")
    db.add(SchoolEdge(project_id=project_id, parent_id=parent_id, child_id=child_id, added_by=by, source=source[:200],
                      created_at=at or now()))
    db.flush()
    _log(db, project_id, parent_id, "edge_added", other=child_id, label=f"{parent.name} > {child.name}", by=by, at=at)
    return True


def remove_edge(db: Session, project_id: int, parent_id: int, child_id: int, by="human") -> bool:
    e = db.scalar(select(SchoolEdge).where(SchoolEdge.project_id == project_id, SchoolEdge.parent_id == parent_id,
                                           SchoolEdge.child_id == child_id))
    if not e:
        return False
    p, c = db.get(School, parent_id), db.get(School, child_id)
    db.delete(e)
    db.flush()
    _log(db, project_id, parent_id, "edge_removed", other=child_id, label=f"{p.name if p else parent_id} > {c.name if c else child_id}", by=by)
    return True


# ---------------------------------------------------------------- members

def find_person(db: Session, name: str) -> Person | None:
    """An existing person matching a written name: exact key, else the only person with that surname."""
    from ...names import parse_name, person_key

    parsed = parse_name(name or "")
    if not parsed:
        return None
    sur, giv = parsed
    key = person_key(sur, giv)
    p = db.scalar(select(Person).where(Person.key == key))
    if not p and not giv:
        rows = db.scalars(select(Person).where(Person.key.like(key.rstrip("|") + "|%"))).all()
        p = rows[0] if len(rows) == 1 else None
    return p


def resolve_person(db: Session, person_id: int | None = None, person_name: str | None = None) -> Person:
    """An existing person by id, or by name (found, else created, so a school can name someone not yet cited)."""
    if person_id:
        p = db.get(Person, person_id)
        if not p:
            raise HTTPException(404, "person not found")
        return p
    from ...names import display_name, parse_name, person_key

    p = find_person(db, person_name or "")
    if p:
        return p
    parsed = parse_name(person_name or "")
    if not parsed:
        raise HTTPException(400, f"can't read “{person_name}” as a person's name")
    sur, giv = parsed
    p = Person(key=person_key(sur, giv), surname=sur, given=giv, name=display_name(sur, giv))
    db.add(p)
    db.flush()
    return p


def add_member(db: Session, project_id: int, school_id: int, person_id: int, circle: str = "member", *, by="human",
               source="", note="", at=None) -> bool:
    """Returns False when the person is already a member."""
    s = get_school(db, project_id, school_id)
    if circle not in CIRCLES:
        raise HTTPException(400, f"circle must be one of {', '.join(CIRCLES)}")
    p = db.get(Person, person_id)
    if not p:
        raise HTTPException(404, "person not found")
    if db.scalar(select(SchoolMember.id).where(SchoolMember.school_id == school_id, SchoolMember.person_id == person_id)):
        return False
    db.add(SchoolMember(project_id=project_id, school_id=school_id, person_id=person_id, circle=circle, added_by=by,
                        source=source[:200], note=note, added_at=at or now()))
    db.flush()
    _log(db, project_id, school_id, "member_added", person_id=person_id, label=f"{p.name} ({circle}) added to {s.name}", by=by, at=at)
    return True


def remove_member(db: Session, project_id: int, school_id: int, person_id: int, by="human") -> SchoolMember | None:
    s = get_school(db, project_id, school_id)
    m = db.scalar(select(SchoolMember).where(SchoolMember.school_id == school_id, SchoolMember.person_id == person_id))
    if not m:
        return None
    p = db.get(Person, person_id)
    db.delete(m)
    db.flush()
    _log(db, project_id, school_id, "member_removed", person_id=person_id, label=f"{p.name if p else person_id} removed from {s.name}", by=by)
    return m
