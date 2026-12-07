"""Universe filters for engagement and compare endpoints: the same Filters and event_query as the universe.

canon.api imports the feature packages while it loads, so it is imported lazily here, at request time.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models import Person, Thinker


def filters(min_events: int = 1, top: int = 60, year_from: Optional[int] = None, year_to: Optional[int] = None,
            kinds: Optional[str] = None, locations: Optional[str] = None, forms: Optional[str] = None,
            self: bool = False, rank: str = "events"):
    """FastAPI dependency with the same query parameters as the universe's Filters."""
    from ...api import Filters

    return Filters(min_events=min_events, top=top, year_from=year_from, year_to=year_to, kinds=kinds,
                   locations=locations, forms=forms, self=self, rank=rank)


def event_rows(db: Session, thinker: Thinker, f):
    from ...api import event_query

    return db.execute(event_query(thinker, f)).all()


def timeline(db: Session, thinker: Thinker, f, leading: int = 12) -> dict:
    """Citations per year of the citing text, and the same for the leading persons on one shared scale."""
    rows = event_rows(db, thinker, f)
    per_year = Counter()
    texts_year: dict[int, set] = defaultdict(set)
    per: dict[int, dict] = {}
    undated = 0
    for e, w in rows:
        d = per.setdefault(e.person_id, {"events": 0, "texts": set(), "by_year": Counter()})
        d["events"] += 1
        d["texts"].add(w.id)
        if w.year is None:
            undated += 1
            continue
        per_year[w.year] += 1
        texts_year[w.year].add(w.id)
        d["by_year"][w.year] += 1
    eligible = {pid: d for pid, d in per.items() if d["events"] >= f.min_events}
    chosen = sorted(eligible.items(), key=lambda kv: (kv[1]["events"], len(kv[1]["texts"])), reverse=True)[:leading]
    names = {p.id: p.name for p in db.scalars(select(Person).where(Person.id.in_([p for p, _ in chosen])))} if chosen else {}
    years = sorted(per_year)
    lo, hi = (years[0], years[-1]) if years else (None, None)
    persons = []
    for pid, d in chosen:
        by = d["by_year"]
        peak = max(by.items(), key=lambda kv: (kv[1], -kv[0])) if by else (None, 0)
        ys = sorted(by)
        persons.append({"id": pid, "name": names.get(pid, "?"), "total": d["events"], "texts": len(d["texts"]),
                        "first_year": ys[0] if ys else None, "last_year": ys[-1] if ys else None,
                        "peak_year": peak[0], "peak_count": peak[1], "by_year": [[y, by[y]] for y in ys]})
    return {"thinker": {"id": thinker.id, "name": thinker.name}, "year_from": lo, "year_to": hi, "undated": undated,
            "years": [{"year": y, "events": per_year[y], "texts": len(texts_year[y])} for y in years],
            "max_count": max((n for p in persons for _, n in p["by_year"]), default=0), "persons": persons,
            "totals": {"events": len(rows), "persons": len(per)}}
