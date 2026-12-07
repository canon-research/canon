"""Harvesting the known tier: a person's works and the papers citing them, from OpenAlex, in a background queue.

One worker thread runs queued jobs one at a time and writes progress into the HarvestJob row. All network access goes
through the integrations layer (canon.integrations), so CANON_OFFLINE and the source's enabled flag are respected.
"""
from __future__ import annotations

import json
import sys
import threading
from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ... import db as dbmod
from ... import demo
from ...integrations import IntegrationError, Offline, config, get_source, service
from ...models import ExternalId, Person, Thinker, Work
from ...names import compatible, first_given, fold
from .models import ExternalPaper, HarvestJob, KnownWork, PaperCite, now
from .util import norm_title, upsert_paper

_lock = threading.Lock()
_thread: threading.Thread | None = None


def under_test() -> bool:
    return "pytest" in sys.modules


def ensure_online():
    if demo.is_demo():
        raise IntegrationError("openalex", "harvesting is disabled in the read-only demo")
    if config.offline():
        raise Offline("openalex", "Canon is offline (CANON_OFFLINE), so nothing can be harvested")


def source():
    src = get_source("openalex")
    if not src.usable():
        raise IntegrationError("openalex", f"OpenAlex is {src.status()}")
    return src


def author_id(db: Session, person: Person) -> str:
    """The person's OpenAlex author id: from a saved link, else the best search match (then saved as a link)."""
    link = db.scalar(select(ExternalId).where(ExternalId.entity == "person", ExternalId.entity_id == person.id,
                                              ExternalId.source == "openalex"))
    if link:
        return link.value
    res = service.search_authors(f"{person.given} {person.surname}".strip(), ["openalex"], 10)
    cands = res["results"]
    if not cands and res["errors"]:
        raise IntegrationError("openalex", "; ".join(res["errors"].values()))
    sur, giv = fold(person.surname), first_given(person.given)

    def score(a: dict) -> tuple:
        nm = (a.get("name") or "").split(",")
        asur = fold(nm[0]) if nm else ""
        agiv = first_given(nm[1]) if len(nm) > 1 else ""
        return (asur == sur, compatible(giv, agiv) if giv else True, a.get("works_count") or 0)

    good = [a for a in cands if a.get("id") and score(a)[0] and score(a)[1]]
    if not good:
        raise IntegrationError("openalex", f"no OpenAlex author found for {person.name}")
    best = max(good, key=score)
    db.add(ExternalId(entity="person", entity_id=person.id, source="openalex", value=best["id"], url=best.get("url"),
                      data=json.dumps(best)))
    db.flush()
    return best["id"]


def match_held(db: Session, person: Person, kws: list[KnownWork]):
    """Flag known works we hold: same normalised title (and year, when both have one) among the person's own texts."""
    held = [(norm_title(w.title), w.year, w.id) for w in db.scalars(
        select(Work).join(Thinker, Thinker.id == Work.thinker_id).where(Thinker.person_id == person.id))]
    for kw in kws:
        kw.held_work_id = next((wid for nt, y, wid in held if nt and nt == kw.norm_title
                                and (y is None or kw.year is None or y == kw.year)), None)


def fetch_works(db: Session, person: Person, aid: str, limit: int = 200) -> list[KnownWork]:
    src = source()
    out = []
    for w in src.author_works(aid, limit):
        if not w.title or not w.id:
            continue
        kw = db.scalar(select(KnownWork).where(KnownWork.person_id == person.id, KnownWork.openalex_id == w.id))
        if kw is None:
            kw = KnownWork(person_id=person.id, openalex_id=w.id, title=w.title[:500], norm_title=norm_title(w.title))
            db.add(kw)
        kw.year, kw.doi, kw.cited_by_count = w.year, w.doi, w.cited_by_count or 0
        out.append(kw)
    db.flush()
    match_held(db, person, out)
    return out


def store_citing(db: Session, kw: KnownWork, works) -> tuple[int, int]:
    """Save works found citing `kw`. Returns (new papers, new citation links)."""
    new_p = new_c = 0
    for w in works:
        if not w.title:
            continue
        p, created = upsert_paper(db, w)
        new_p += created
        if not db.scalar(select(PaperCite.id).where(PaperCite.paper_id == p.id, PaperCite.known_work_id == kw.id)):
            db.add(PaperCite(paper_id=p.id, known_work_id=kw.id))
            new_c += 1
    db.flush()
    return new_p, new_c


def queue_person(db: Session, project_id: int, person_id: int, max_works: int = 25) -> HarvestJob:
    ensure_online()
    live = db.scalar(select(HarvestJob).where(HarvestJob.person_id == person_id, HarvestJob.project_id == project_id,
                                              HarvestJob.status.in_(("queued", "running"))))
    if live:
        return live
    job = HarvestJob(project_id=project_id, person_id=person_id, max_works=max(1, min(max_works, 100)),
                     step="queued")
    db.add(job)
    db.commit()
    kick()
    return job


def run_job(job_id: int):
    with dbmod.SessionLocal() as db:
        job = db.get(HarvestJob, job_id)
        if not job or job.status != "queued":
            return
        job.status, job.started_at, job.step = "running", now(), "finding the author"
        db.commit()
        try:
            ensure_online()
            person = db.get(Person, job.person_id)
            aid = author_id(db, person)
            job.step = "listing works"
            db.commit()
            kws = fetch_works(db, person, aid)
            job.works_found = len(kws)
            todo = sorted((k for k in kws if k.cited_by_count), key=lambda k: -k.cited_by_count)[:job.max_works]
            job.total, job.step = len(todo), "fetching citing papers"
            db.commit()
            src = source()
            for kw in todo:
                db.refresh(job)
                if job.cancel:
                    job.status, job.step = "cancelled", "cancelled"
                    break
                p, c = store_citing(db, kw, src.citations(kw.openalex_id, 200))
                kw.citations_at, kw.citations_found = now(), db.scalar(
                    select(func.count()).select_from(PaperCite).where(PaperCite.known_work_id == kw.id))
                job.progress += 1
                job.papers_added += p
                job.citations_added += c
                job.step = f"fetched citing papers for {job.progress} of {job.total} works"
                db.commit()
            else:
                job.status, job.step = "done", "done"
        except IntegrationError as e:
            db.rollback()
            job = db.get(HarvestJob, job_id)
            job.status, job.error, job.step = "failed", str(e)[:1000], "failed"
        except Exception as e:  # never leave a job stuck in "running"
            db.rollback()
            job = db.get(HarvestJob, job_id)
            job.status, job.error, job.step = "failed", f"{e.__class__.__name__}: {e}"[:1000], "failed"
        job.finished_at = now()
        db.commit()


def run_all():
    """Run queued jobs until none are left (the worker thread's loop; tests call it directly)."""
    while True:
        with dbmod.SessionLocal() as db:
            jid = db.scalar(select(HarvestJob.id).where(HarvestJob.status == "queued").order_by(HarvestJob.id).limit(1))
        if jid is None:
            return
        run_job(jid)


def _worker():
    global _thread
    try:
        run_all()
    finally:
        with _lock:
            _thread = None


def kick():
    """Start the worker if it is not running. Does nothing under pytest (tests call run_all themselves)."""
    global _thread
    if under_test():
        return
    with _lock:
        if _thread is None or not _thread.is_alive():
            _thread = threading.Thread(target=_worker, name="triage-harvest", daemon=True)
            _thread.start()


def resume():
    """After a restart: a job that was running when the process stopped goes back in the queue."""
    with dbmod.SessionLocal() as db:
        for j in db.scalars(select(HarvestJob).where(HarvestJob.status == "running")):
            j.status, j.progress, j.step = "queued", 0, "queued"
        db.commit()
        pending = db.scalar(select(func.count()).select_from(HarvestJob).where(HarvestJob.status == "queued"))
    if pending:
        kick()


def job_out(j: HarvestJob, person: str = "") -> dict:
    iso = lambda d: d.isoformat() if d else None  # noqa: E731
    return {"id": j.id, "kind": j.kind, "person_id": j.person_id, "person": person, "status": j.status, "step": j.step,
            "progress": j.progress, "total": j.total, "works_found": j.works_found, "papers_added": j.papers_added,
            "citations_added": j.citations_added, "error": j.error or None, "created_at": iso(j.created_at),
            "started_at": iso(j.started_at), "finished_at": iso(j.finished_at)}


def coverage(db: Session, person: Person) -> dict:
    """Held versus known for one person: the "170/171 works harvested" accounting."""
    kws = list(db.scalars(select(KnownWork).where(KnownWork.person_id == person.id)))
    held_total = db.scalar(select(func.count()).select_from(Work).join(Thinker, Thinker.id == Work.thinker_id)
                           .where(Thinker.person_id == person.id)) or 0
    cites = db.scalar(select(func.count()).select_from(PaperCite).join(KnownWork, KnownWork.id == PaperCite.known_work_id)
                      .where(KnownWork.person_id == person.id)) or 0
    link = db.scalar(select(ExternalId).where(ExternalId.entity == "person", ExternalId.entity_id == person.id,
                                              ExternalId.source == "openalex"))
    harvested = [k for k in kws if k.citations_at]
    last = max((k.citations_at for k in harvested), default=None)
    return {"person_id": person.id, "name": person.name, "known_works": len(kws),
            "works_harvested": len(harvested), "held_texts": held_total,
            "known_held": sum(1 for k in kws if k.held_work_id), "citations_harvested": cites,
            "citations_expected": sum(k.cited_by_count for k in kws), "openalex_id": link.value if link else None,
            "last_harvested": last.isoformat() if last else None}


def known_works_out(db: Session, person_id: int) -> list[dict]:
    rows = db.scalars(select(KnownWork).where(KnownWork.person_id == person_id).order_by(KnownWork.cited_by_count.desc()))
    return [{"id": k.id, "title": k.title, "year": k.year, "doi": k.doi, "cited_by_count": k.cited_by_count,
             "held": k.held_work_id is not None, "held_work_id": k.held_work_id,
             "citing_papers": k.citations_found, "harvested": k.citations_at is not None} for k in rows]
