"""Feature packages. Each subpackage of canon.features is discovered and imported automatically.

A feature package may define, at module level:

    router: fastapi.APIRouter         mounted on the app
    ORDER: int                        hook order (lower first; default 100). Projects is 0.
    export_project(db, project_id) -> dict
    import_project(db, project_id, data: dict, ctx: canon.portable.ImportCtx) -> None
    seed_demo(db, project_id) -> None   fill the read-only demo with example content (no AI, no network)
    static_paths(db, project_id) -> list[str]  GET paths (with any query string) the static demo must serve

Models defined in a feature register on canon.db.Base when the package is imported, so init_db creates their
tables. See docs/ARCHITECTURE.md.
"""
from __future__ import annotations

import importlib
import pkgutil
from functools import lru_cache


@lru_cache(maxsize=1)
def all_features() -> tuple:
    mods = []
    for m in pkgutil.iter_modules(__path__):
        if m.name.startswith("_"):
            continue
        mods.append(importlib.import_module(f"{__name__}.{m.name}"))
    return tuple(sorted(mods, key=lambda mod: (getattr(mod, "ORDER", 100), mod.__name__)))


def hooks(name: str):
    """(feature short name, function) for every feature that defines `name`."""
    for mod in all_features():
        fn = getattr(mod, name, None)
        if fn is not None:
            yield mod.__name__.rsplit(".", 1)[-1], fn
