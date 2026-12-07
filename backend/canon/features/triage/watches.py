"""Citation watches: look for new papers citing a person's (or school's) works, on a schedule or on demand."""
from __future__ import annotations

import json
import os
import threading
import time
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ... import db as dbmod
from ... import demo
from ...integrations import IntegrationError, Offline, config
from ...integrations.sources.openalex import SELECT, to_work
from ...models import Person
from .engine import schools_cone
from .jobs import ensure_online, source, store_citing, under_test
from .models import ExternalPaper, KnownWork, Watch, now
from .util import loads

INTERVAL_DAYS = {"weekly": 7, "monthly": 30, "quarterly": 91}
MAX_WORKS = 40  # works asked about per check: the most cited of the watched persons' known works


def person_ids(db: Session, w: Watch) -> list[int]:
    if w.person_id:
        return [w.person_id]
    return schools_cone(db, w.project_id, w.school_id, True) if w.school_id else []


def citing_since(src, openalex_id: str, since: str, limit: int = 50):
    """Works citing `openalex_id` published on or after `since` (YYYY-MM-DD), newest first."""
    rows = src._list("/works", filter=f"cites:{openalex_id},from_publication_date:{since}", select=SELECT,
                     sort="publication_date:desc", **{"per-page": limit})
    return [to_work(r) for r in rows]


def check(db: Session, w: Watch) -> dict:
    """Ask OpenAlex for papers citing the watched works that appeared since the last check; store the new ones."""
    ensure_online()
    src = source()
    pids = person_ids(db, w)
    kws = list(db.scalars(select(KnownWork).where(KnownWork.person_id.in_(pids), KnownWork.openalex_id.is_not(None))
                          .order_by(KnownWork.cited_by_count.desc()).limit(MAX_WORKS))) if pids else []
    if not kws:
        w.last_error = "Nothing to check yet: harvest this person's works first."
        db.commit()
        return {"checked_works": 0, "new": 0, "note": w.last_error}
    since = (w.last_checked or w.created_at).date().isoformat()
    seen = set(loads(w.seen, []))
    new_ids: list[int] = []
    try:
        for kw in kws:
            found = citing_since(src, kw.openalex_id, since)
            store_citing(db, kw, found)
            for x in found:
                pid = db.scalar(select(ExternalPaper.id).where(ExternalPaper.openalex_id == x.id))
                if pid and pid not in seen:
                    seen.add(pid)
                    new_ids.append(pid)
    except IntegrationError as e:
        db.rollback()
        w = db.get(Watch, w.id)
        w.last_error = str(e)[:500]
        db.commit()
        raise
    w.new_count += len(new_ids)
    w.seen, w.last_checked, w.last_error = json.dumps(sorted(seen)), now(), ""
    db.commit()
    return {"checked_works": len(kws), "new": len(new_ids), "paper_ids": new_ids, "note": ""}


def due(w: Watch) -> bool:
    last = w.last_checked or w.created_at
    return now() - (last if last.tzinfo else last.replace(tzinfo=now().tzinfo)) >= timedelta(days=INTERVAL_DAYS.get(w.schedule, 30))


def check_due():
    """One pass over every watch that is due (the scheduler calls this hourly)."""
    with dbmod.SessionLocal() as db:
        ids = [x.id for x in db.scalars(select(Watch)) if due(x)]
    for wid in ids:
        with dbmod.SessionLocal() as db:
            w = db.get(Watch, wid)
            try:
                check(db, w)
            except (IntegrationError, Offline):
                pass  # recorded in last_error; try again next pass
            except Exception as e:
                w.last_error = f"{e.__class__.__name__}: {e}"[:500]
                db.commit()


_started = False


def start_scheduler() -> bool:
    """Start the hourly check. Not in tests, the demo, offline installs, or when CANON_WATCHES=0."""
    global _started
    if _started or under_test() or demo.is_demo() or config.offline() or os.environ.get("CANON_WATCHES", "1") == "0":
        return False
    _started = True

    def loop():
        while True:
            try:
                check_due()
            except Exception:
                pass
            time.sleep(3600)

    threading.Thread(target=loop, name="triage-watches", daemon=True).start()
    return True


def watch_out(db: Session, w: Watch) -> dict:
    p = db.get(Person, w.person_id) if w.person_id else None
    last = w.last_checked
    return {"id": w.id, "person_id": w.person_id, "school_id": w.school_id, "name": p.name if p else f"School {w.school_id}",
            "kind": "person" if w.person_id else "school", "schedule": w.schedule, "new_count": w.new_count,
            "last_checked": last.isoformat() if last else None, "last_error": w.last_error or None,
            "created_at": w.created_at.isoformat() if w.created_at else None, "due": due(w)}
