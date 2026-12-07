"""Public read-only demo mode (CANON_DEMO=1).

- Every request that is not GET/HEAD/OPTIONS under /api is refused with 403.
- Routes that would reach an outside service or reveal settings are refused with 403 as well.
- Per-IP rate limit on /api (CANON_DEMO_RATE_LIMIT requests per minute, default 60).
- The integrations HTTP layer and the LLM provider refuse to run (see integrations/http.py and llm.py).

The mode is read from the environment on every request, so it can be switched in tests.
"""
from __future__ import annotations

import os
import threading
import time
from collections import deque

from fastapi import Request
from fastapi.responses import JSONResponse

MESSAGE = "This is a read-only demo. Install Canon to use your own corpus."
DISABLED_MESSAGE = "disabled in demo: outside services, AI and settings are switched off in the read-only demo."
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
# GET routes that call outside services, or expose or manage integration settings.
BLOCKED_PREFIXES = ("/api/integrations", "/api/discover", "/api/zotero", "/api/harvest")
BLOCKED_SUFFIXES = ("/candidates",)
WINDOW = 60.0


def is_demo() -> bool:
    return os.environ.get("CANON_DEMO", "").strip().lower() in ("1", "true", "yes", "on")


def rate_limit() -> int:
    try:
        return max(1, int(os.environ.get("CANON_DEMO_RATE_LIMIT", "60")))
    except ValueError:
        return 60


class DemoDisabled(RuntimeError):
    pass


def ensure_not_demo(what: str = "this"):
    if is_demo():
        raise DemoDisabled(f"{what} is disabled in demo")


_hits: dict[str, deque] = {}
_lock = threading.Lock()
_last_prune = 0.0


def reset_limits():
    with _lock:
        _hits.clear()


def client_ip(request: Request) -> str:
    h = request.headers
    ip = h.get("x-real-ip") or (h.get("x-forwarded-for") or "").split(",")[0].strip()
    return ip or (request.client.host if request.client else "unknown")


def _allow(ip: str) -> tuple[bool, int]:
    global _last_prune
    now = time.monotonic()
    limit = rate_limit()
    with _lock:
        if now - _last_prune > WINDOW:
            _last_prune = now
            for k in [k for k, q in _hits.items() if not q or now - q[-1] > WINDOW]:
                del _hits[k]
        q = _hits.setdefault(ip, deque())
        while q and now - q[0] > WINDOW:
            q.popleft()
        if len(q) >= limit:
            return False, max(1, int(WINDOW - (now - q[0])) + 1)
        q.append(now)
        return True, 0


async def demo_middleware(request: Request, call_next):
    if not is_demo():
        return await call_next(request)
    path = request.url.path
    if not (path == "/api" or path.startswith("/api/")):
        return await call_next(request)
    ok, retry = _allow(client_ip(request))
    if not ok:
        return JSONResponse({"detail": "Too many requests. Please slow down."}, status_code=429,
                            headers={"Retry-After": str(retry)})
    if request.method not in SAFE_METHODS:
        return JSONResponse({"detail": MESSAGE}, status_code=403)
    if path.startswith(BLOCKED_PREFIXES) or path.endswith(BLOCKED_SUFFIXES):
        return JSONResponse({"detail": DISABLED_MESSAGE}, status_code=403)
    return await call_next(request)
