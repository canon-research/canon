"""Dump every GET response the frontend needs for the sample corpus as static JSON (for the no-server demo).

    python backend/scripts/build_static_demo.py [output_dir]

Default output: frontend/public/demo-data (git-ignored). Builds the demo database from sample_corpus, then calls the
real API (FastAPI TestClient, CANON_DEMO=1) so the files are exactly what the server would answer.

File naming (mirrored by frontend/src/staticDemo.ts):  /api<path>[?<query>]  ->  <path>[~<query>].json
Extra files that are not API responses:
  search-index.json              page texts + work metadata, for client-side search
  thinkers/<id>/events.json      every citation event, so universe/ledger filters can be computed in the browser
"""
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

os.environ["CANON_DEMO"] = "1"
os.environ["CANON_DEMO_RATE_LIMIT"] = "1000000"
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from canon.demo_build import REPO, build_demo_db  # noqa: E402

DEFAULT_QUERY = "min_events=1&top=60&rank=events&self=false"  # == filterQuery(defaultFilters) in frontend/src/api.ts


def main(out: Path):
    tmp = Path(tempfile.mkdtemp(prefix="canon-static-"))
    db_path = build_demo_db(tmp / "canon-demo.db")
    os.environ["CANON_DEMO_DB"] = str(db_path)
    os.environ["DATABASE_URL"] = f"sqlite:///{db_path}"
    from canon import db as dbmod

    # canon.db picked its engine at import time; point it at the database built just now (never a stale temp copy)
    dbmod.engine.dispose()
    dbmod.engine = dbmod.make_engine(os.environ["DATABASE_URL"])
    dbmod.SessionLocal.configure(bind=dbmod.engine)

    from fastapi.testclient import TestClient
    from sqlalchemy import select

    from canon import db as dbmod
    from canon.api import app
    from canon.models import CitationEvent, CitedWork, Person, PersonVariant, TextChunk, Thinker, Work

    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    n = {"files": 0}

    def write(rel: str, data):
        p = out / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        n["files"] += 1

    with TestClient(app) as c:
        def dump(path: str, query: str = ""):
            r = c.get("/api" + path + ("?" + query if query else ""))
            if r.status_code != 200:
                raise RuntimeError(f"GET {path}?{query} -> {r.status_code} {r.text[:200]}")
            write(path.lstrip("/") + ("~" + query if query else "") + ".json", r.json())
            return r.json()

        meta = dump("/meta")
        assert meta == {"demo": True}, meta
        dump("/health")
        thinkers = dump("/thinkers")
        with dbmod.SessionLocal() as s:
            for t in thinkers:
                tid = t["id"]
                dump(f"/thinkers/{tid}")
                for w in dump(f"/thinkers/{tid}/works"):
                    dump(f"/works/{w['id']}")
                    for pg in range(1, w["pages"] + 1):
                        dump(f"/works/{w['id']}/pages/{pg}")
                uni = dump(f"/thinkers/{tid}/universe", DEFAULT_QUERY)
                thinker = s.get(Thinker, tid)

                # every person with a ledger (not just the ones in the default universe): all cited persons
                rows = s.execute(select(CitationEvent, Work).join(Work, Work.id == CitationEvent.work_id)
                                 .where(Work.thinker_id == tid, CitationEvent.status != "rejected",
                                        CitationEvent.person_id.is_not(None))).all()
                pids = sorted({e.person_id for e, _ in rows})
                cwids = sorted({e.cited_work_id for e, _ in rows if e.cited_work_id})
                for pid in pids:
                    dump(f"/thinkers/{tid}/ledger/{pid}", DEFAULT_QUERY)
                    dump(f"/links/person/{pid}")
                for cid in cwids:
                    dump(f"/links/cited_work/{cid}")

                persons = {p.id: {"name": p.name, "variants": [v.variant for v in s.scalars(
                    select(PersonVariant).where(PersonVariant.person_id == p.id))]}
                    for p in s.scalars(select(Person).where(Person.id.in_(pids)))}
                cited = {cw.id: {"title": cw.title or f"Untitled work ({cw.year})", "year": cw.year}
                         for cw in s.scalars(select(CitedWork).where(CitedWork.id.in_(cwids)))} if cwids else {}
                printed = {(ch.work_id, ch.page): ch.printed_page for ch in s.scalars(
                    select(TextChunk).where(TextChunk.work_id.in_([w.id for _, w in rows])))}
                works = {w.id: {"title": w.title, "year": w.year, "kind": w.kind} for _, w in rows}
                events = [{"id": e.id, "work_id": e.work_id, "person_id": e.person_id, "page": e.page,
                           "printed_page": printed.get((e.work_id, e.page)), "location": e.location, "form": e.form,
                           "marker": e.marker, "snippet": e.snippet, "note_text": e.note_text,
                           "confidence": round(e.confidence, 2), "method": e.method, "cited_work_id": e.cited_work_id,
                           "status": e.status} for e, _ in sorted(rows, key=lambda r: (r[1].year or 0, r[1].id, r[0].page, r[0].id))]
                write(f"thinkers/{tid}/events.json", {
                    "thinker": {"id": thinker.id, "name": thinker.name, "person_id": thinker.person_id, "texts": t["works"]},
                    "persons": persons, "cited_works": cited, "works": works, "events": events})

            from canon.features import hooks
            from canon.features.projects import ensure_default_project

            pid = ensure_default_project(s).id
            for _name, fn in hooks("static_paths"):
                for p in fn(s, pid):
                    path, _, query = p.partition("?")
                    dump(path, query)

            chunks = s.execute(select(Work.id, TextChunk.page, TextChunk.printed_page, TextChunk.text)
                               .join(TextChunk, TextChunk.work_id == Work.id).order_by(Work.id, TextChunk.page)).all()
            wmeta = {w.id: {"title": w.title, "year": w.year, "kind": w.kind, "thinker_id": w.thinker_id,
                            "thinker": w.thinker.name} for w in s.scalars(select(Work))}
            write("search-index.json", {"works": wmeta, "pages": [list(r) for r in chunks]})
    dbmod.engine.dispose()
    shutil.rmtree(tmp, ignore_errors=True)
    size = sum(f.stat().st_size for f in out.rglob("*") if f.is_file())
    print(f"{n['files']} files, {size / 1024:.0f} KB written to {out}")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else REPO / "frontend" / "public" / "demo-data")
