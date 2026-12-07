"""API routers, discovered automatically: each module here that defines `router` (a FastAPI APIRouter) is mounted."""
from __future__ import annotations

import importlib
import pkgutil


def all_routers():
    out = []
    for m in sorted(pkgutil.iter_modules(__path__), key=lambda m: m.name):
        if m.name.startswith("_"):
            continue
        mod = importlib.import_module(f"{__name__}.{m.name}")
        r = getattr(mod, "router", None)
        if r is not None:
            out.append(r)
    from ..features import all_features

    for mod in all_features():
        r = getattr(mod, "router", None)
        if r is not None:
            out.append(r)
    return out
