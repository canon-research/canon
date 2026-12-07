"""Build the demo database: the fictional sample corpus ingested, citations extracted."""
from __future__ import annotations

import os
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DEFAULT_DB = REPO / "backend" / "demo_data" / "canon-demo.db"


def build_demo_db(dest: Path | str = DEFAULT_DB, corpus: Path | str | None = None) -> Path:
    from sqlalchemy import text

    from . import db as dbmod
    from .store import ingest_folder

    dest = Path(dest)
    corpus = Path(corpus or os.environ.get("CANON_SAMPLE_CORPUS", REPO / "sample_corpus"))
    dest.parent.mkdir(parents=True, exist_ok=True)
    for ext in ("", "-wal", "-shm", "-journal"):
        Path(str(dest) + ext).unlink(missing_ok=True)
    eng = dbmod.make_engine(f"sqlite:///{dest}")
    dbmod.init_db(eng)
    with dbmod.sessionmaker(bind=eng)() as s:
        report = ingest_folder(s, corpus)
        if report["errors"] or not report["events"]:
            raise RuntimeError(f"demo corpus did not ingest cleanly: {report}")
        from .features import hooks
        from .features.projects import ensure_default_project

        project = ensure_default_project(s)
        project.name, project.description = "Sample: land, credit and the state", (
            "Four fictional thinkers on property, credit and state formation, with example analyses.")
        s.commit()
        for _name, fn in hooks("seed_demo"):  # example content for every feature, made without AI or network
            fn(s, project.id)
            s.commit()
    with eng.connect() as c:  # fold the WAL into the file so a single read-only file remains
        c.execute(text("PRAGMA wal_checkpoint(TRUNCATE)"))
        c.execute(text("PRAGMA journal_mode=DELETE"))
        c.execute(text("VACUUM"))
    eng.dispose()
    return dest
