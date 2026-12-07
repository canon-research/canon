"""Portable references, so a project exported from one Canon install can be imported into another.

Database ids differ between installs, so exports name things by stable keys instead:

    thinker      -> its name                       ("Thornfield, Ada")
    person       -> Person.key                     ("polanyi|k")
    cited work   -> "<person key>::<work key>"
    held work    -> Work.sha256
    event        -> CitationEvent.ext_key (falls back to "<work sha>:<page>:<id>")
    page         -> "<work sha>:<page>"

`Refs` turns ids into keys (export); `ImportCtx` turns keys back into ids (import), creating persons and cited works
when they are missing.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import CitationEvent, CitedWork, Person, TextChunk, Thinker, Work


class Refs:
    def __init__(self, db: Session):
        self.db = db

    def thinker(self, tid: int | None) -> str | None:
        t = self.db.get(Thinker, tid) if tid else None
        return t.name if t else None

    def person(self, pid: int | None) -> str | None:
        p = self.db.get(Person, pid) if pid else None
        return p.key if p else None

    def cited_work(self, cid: int | None) -> str | None:
        cw = self.db.get(CitedWork, cid) if cid else None
        if not cw:
            return None
        p = self.db.get(Person, cw.person_id)
        return f"{p.key}::{cw.key}" if p else None

    def work(self, wid: int | None) -> str | None:
        w = self.db.get(Work, wid) if wid else None
        return w.sha256 if w else None

    def event(self, eid: int | None) -> str | None:
        e = self.db.get(CitationEvent, eid) if eid else None
        if not e:
            return None
        if e.ext_key:
            return e.ext_key
        w = self.db.get(Work, e.work_id)
        return f"{w.sha256}:{e.page}:{e.id}" if w else None


class ImportCtx:
    """Resolves exported keys to ids in this database. Unknown keys resolve to None (the link is dropped)."""

    def __init__(self, db: Session, thinker_map: dict[str, int] | None = None):
        self.db = db
        self.thinker_map = thinker_map or {}
        self.warnings: list[str] = []

    def thinker(self, name: str | None) -> int | None:
        if not name:
            return None
        if name in self.thinker_map:
            return self.thinker_map[name]
        t = self.db.scalar(select(Thinker).where(Thinker.name == name))
        return t.id if t else None

    def person(self, key: str | None, name: str | None = None) -> int | None:
        if not key:
            return None
        p = self.db.scalar(select(Person).where(Person.key == key))
        if p:
            return p.id
        surname, _, given = key.partition("|")
        p = Person(key=key, surname=surname.title(), given=given.title(),
                   name=name or (f"{surname.title()}, {given.title()}" if given else surname.title()))
        self.db.add(p)
        self.db.flush()
        return p.id

    def cited_work(self, ref: str | None, title: str | None = None, year: int | None = None) -> int | None:
        if not ref or "::" not in ref:
            return None
        pkey, wkey = ref.split("::", 1)
        pid = self.person(pkey)
        cw = self.db.scalar(select(CitedWork).where(CitedWork.person_id == pid, CitedWork.key == wkey))
        if cw:
            return cw.id
        cw = CitedWork(person_id=pid, key=wkey, title=title or wkey, year=year)
        self.db.add(cw)
        self.db.flush()
        return cw.id

    def work(self, sha: str | None) -> int | None:
        if not sha:
            return None
        return self.db.scalar(select(Work.id).where(Work.sha256 == sha).limit(1))

    def event(self, ref: str | None) -> int | None:
        if not ref:
            return None
        eid = self.db.scalar(select(CitationEvent.id).where(CitationEvent.ext_key == ref).limit(1))
        if eid:
            return eid
        parts = ref.split(":")
        if len(parts) == 3:
            wid = self.work(parts[0])
            if wid:
                return self.db.scalar(select(CitationEvent.id).where(
                    CitationEvent.work_id == wid, CitationEvent.page == int(parts[1])).limit(1))
        return None

    def chunk(self, ref: str | None) -> int | None:
        if not ref or ":" not in ref:
            return None
        sha, page = ref.rsplit(":", 1)
        wid = self.work(sha)
        return self.db.scalar(select(TextChunk.id).where(TextChunk.work_id == wid, TextChunk.page == int(page))) if wid else None


def chunk_ref(db: Session, chunk_id: int | None) -> str | None:
    ch = db.get(TextChunk, chunk_id) if chunk_id else None
    if not ch:
        return None
    w = db.get(Work, ch.work_id)
    return f"{w.sha256}:{ch.page}" if w else None
