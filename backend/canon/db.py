"""Database engine and session. SQLite by default; set DATABASE_URL for Postgres."""
import os

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

def _demo_url() -> str | None:
    """In demo mode (CANON_DEMO=1, no DATABASE_URL) serve a prebuilt SQLite file.

    The file is copied to the temp dir at start-up, so it works on read-only deployments such as Vercel
    (only /tmp is writable there). If the prebuilt file is missing it is built from the sample corpus.
    """
    if os.environ.get("DATABASE_URL") or os.environ.get("CANON_DEMO", "").strip().lower() not in ("1", "true", "yes", "on"):
        return None
    import shutil
    import tempfile
    from pathlib import Path

    from .demo_build import DEFAULT_DB, build_demo_db

    src = Path(os.environ.get("CANON_DEMO_DB", DEFAULT_DB))
    dst = Path(tempfile.gettempdir()) / "canon-demo" / "canon-demo.db"
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src.is_file():
        if not dst.is_file() or dst.stat().st_mtime < src.stat().st_mtime:
            shutil.copyfile(src, dst)
    elif not dst.is_file():
        build_demo_db(dst)
    return f"sqlite:///{dst}"


class Base(DeclarativeBase):
    pass


def make_engine(url: str):
    kwargs = {}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    eng = create_engine(url, **kwargs)
    if url.startswith("sqlite"):
        @event.listens_for(eng, "connect")
        def _pragmas(dbapi_conn, _):
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            if not os.environ.get("CANON_DEMO"):
                cur.execute("PRAGMA journal_mode=WAL")
            cur.close()
    return eng


def dialect() -> str:
    return engine.dialect.name


def init_db(eng=None):
    from . import embed, models  # noqa: F401
    from .features import all_features
    from .search import ensure_search_index

    all_features()  # import feature models so their tables exist
    eng = eng or engine
    Base.metadata.create_all(eng)
    ensure_search_index(eng)
    from .features.projects import ensure_default_project

    with sessionmaker(bind=eng)() as s:
        ensure_default_project(s)


# Resolved after everything else is defined: building the demo DB imports the models, which import Base.
DATABASE_URL = os.environ.get("DATABASE_URL") or _demo_url() or "sqlite:///./canon.db"
engine = make_engine(DATABASE_URL)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
