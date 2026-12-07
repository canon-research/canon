"""Is the optional sample corpus loaded in a project?

Suggestions that only make sense for the sample (example searches written for it) are shown only when it is;
everything else in the app works from the user's own texts. Matched by file hash, so no names are hard-coded.
"""
from __future__ import annotations

import hashlib
from functools import lru_cache

from sqlalchemy import select
from sqlalchemy.orm import Session


@lru_cache(maxsize=1)
def sample_hashes() -> frozenset[str]:
    from .api import SAMPLE

    if not SAMPLE.is_dir():
        return frozenset()
    return frozenset(hashlib.sha256(p.read_bytes()).hexdigest() for p in SAMPLE.rglob("*")
                     if p.is_file() and p.name.lower() != "readme.md")


def loaded(db: Session, project_id: int) -> bool:
    from .features.projects import thinker_ids
    from .models import Work

    hs = sample_hashes()
    if not hs:
        return False
    ids = thinker_ids(db, project_id)
    return bool(ids) and db.scalar(
        select(Work.id).where(Work.thinker_id.in_(ids), Work.sha256.in_(hs)).limit(1)) is not None
