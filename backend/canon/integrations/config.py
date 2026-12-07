"""Integration settings.

A setting is read from the environment first, then from the `settings` table (saved from the Integrations
page). Nothing here is required: with no settings at all, every keyless integration works and every keyed
one reports itself as "needs a key".

Global settings:
  CANON_OFFLINE          1/true: never touch the network; only cached responses are used.
  CANON_CONTACT_EMAIL    Sent to services that ask for a contact (OpenAlex, Crossref and Unpaywall "polite pools").
                         Never hardcoded; unset means anonymous requests (Unpaywall then stays off).
  CANON_CACHE_DAYS       How long cached responses stay fresh (default 14).
  CANON_<SOURCE>_ENABLED 0/false switches one integration off, e.g. CANON_CORE_ENABLED=0.
"""
from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass

from sqlalchemy import select

TRUE = {"1", "true", "yes", "on"}
FALSE = {"0", "false", "no", "off"}


@dataclass(frozen=True)
class SettingSpec:
    key: str
    label: str
    secret: bool = False
    help: str = ""
    default: str = ""


GLOBAL_SETTINGS = [
    SettingSpec("CANON_CONTACT_EMAIL", "Contact email for polite API pools",
                help="OpenAlex, Crossref and Unpaywall ask callers to identify themselves. Used only in request headers."),
    SettingSpec("CANON_OFFLINE", "Offline mode", help="Set to 1 to stop all network calls. Cached results still work."),
    SettingSpec("CANON_CACHE_DAYS", "Cache lifetime in days", default="14"),
]

_lock = threading.Lock()
_cache: dict[str, str] = {}
_cache_at = 0.0
_TTL = 5.0  # seconds; settings saved from the UI show up within this time


def _db_values() -> dict[str, str]:
    global _cache, _cache_at
    with _lock:
        if time.monotonic() - _cache_at < _TTL:
            return _cache
    from .. import db as dbmod
    from ..models import Setting

    try:
        with dbmod.SessionLocal() as s:
            vals = {r.key: r.value for r in s.scalars(select(Setting))}
    except Exception:  # table not created yet
        vals = {}
    with _lock:
        _cache, _cache_at = vals, time.monotonic()
    return vals


def invalidate():
    global _cache_at
    with _lock:
        _cache_at = 0.0


def get(key: str, default: str = "") -> str:
    v = os.environ.get(key)
    if v is not None and v != "":
        return v
    v = _db_values().get(key)
    return v if v not in (None, "") else default


def get_bool(key: str, default: bool = False) -> bool:
    v = get(key, "").strip().lower()
    if v in TRUE:
        return True
    if v in FALSE:
        return False
    return default


def from_env(key: str) -> bool:
    return bool(os.environ.get(key))


def offline() -> bool:
    return get_bool("CANON_OFFLINE")


def contact_email() -> str:
    return get("CANON_CONTACT_EMAIL").strip()


def cache_days() -> float:
    try:
        return max(0.0, float(get("CANON_CACHE_DAYS", "14")))
    except ValueError:
        return 14.0


def save(values: dict[str, str | None]):
    """Save settings to the database. An empty value or None deletes the saved value."""
    from .. import db as dbmod
    from ..models import Setting

    with dbmod.SessionLocal() as s:
        for k, v in values.items():
            row = s.get(Setting, k)
            if v in (None, ""):
                if row:
                    s.delete(row)
            elif row:
                row.value = str(v)
            else:
                s.add(Setting(key=k, value=str(v)))
        s.commit()
    invalidate()


def mask(value: str) -> str:
    if not value:
        return ""
    return "•" * 6 + value[-4:] if len(value) > 8 else "•" * 6
