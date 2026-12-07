"""Optional connections to free outside services. See docs/INTEGRATIONS.md.

Everything here is optional: Canon works fully offline without any of it.
"""
from __future__ import annotations

import importlib
import pkgutil

from .base import ExtAuthor, ExtWork, OALink, Source, norm_doi  # noqa: F401
from .http import IntegrationError, NotConfigured, Offline  # noqa: F401

_registry: dict[str, Source] | None = None


def registry() -> dict[str, Source]:
    """All sources, discovered from canon/integrations/sources/*.py (each defines SOURCE)."""
    global _registry
    if _registry is None:
        from . import sources

        found: dict[str, Source] = {}
        for m in sorted(pkgutil.iter_modules(sources.__path__), key=lambda m: m.name):
            if m.name.startswith("_"):
                continue
            mod = importlib.import_module(f"{sources.__name__}.{m.name}")
            src = getattr(mod, "SOURCE", None)
            if isinstance(src, Source):
                found[src.name] = src
        _registry = found
    return _registry


def get_source(name: str) -> Source:
    src = registry().get(name)
    if src is None:
        raise KeyError(name)
    return src


def with_capability(cap: str, usable_only: bool = True) -> list[Source]:
    return [s for s in registry().values() if cap in s.capabilities and (s.usable() or not usable_only)]
