"""The one HTTP client every integration uses: cached, rate-limited, polite, and switchable off.

- Responses are cached in the `http_cache` table (successes for CANON_CACHE_DAYS, 404s for a day), so a lookup
  made once works again offline and costs the outside service nothing.
- Each source has its own rate limit (minimum interval between requests, shared across threads).
- 429 and 5xx responses are retried with backoff, honouring Retry-After.
- With CANON_OFFLINE=1 nothing leaves the machine: cached responses are served and everything else raises Offline.
- Tests swap the transport with `set_transport(httpx.MockTransport(...))`, so CI never makes live calls.
"""
from __future__ import annotations

import hashlib
import json
import threading
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx

from . import config

USER_AGENT = "CanonResearch/0.2 (+https://github.com/canon-research/canon)"
MAX_BYTES = 80 * 1024 * 1024


class IntegrationError(RuntimeError):
    def __init__(self, source: str, message: str, status: int | None = None):
        super().__init__(f"{source}: {message}")
        self.source, self.status = source, status


class Offline(IntegrationError):
    pass


class NotConfigured(IntegrationError):
    pass


_transport: httpx.BaseTransport | None = None
_client: httpx.Client | None = None
_client_lock = threading.Lock()
_rate_lock = threading.Lock()
_next_slot: dict[str, float] = {}
_sleep = time.sleep  # tests replace this


def set_transport(t: httpx.BaseTransport | None):
    """For tests: route every request through `t` (e.g. httpx.MockTransport). None restores the network."""
    global _transport, _client
    with _client_lock:
        _transport = t
        if _client is not None:
            _client.close()
        _client = None
    with _rate_lock:
        _next_slot.clear()


def client() -> httpx.Client:
    global _client
    with _client_lock:
        if _client is None:
            _client = httpx.Client(transport=_transport, timeout=httpx.Timeout(30.0, connect=10.0),
                                   follow_redirects=True)
        return _client


def user_agent() -> str:
    mail = config.contact_email()
    return f"{USER_AGENT[:-1]}; mailto:{mail})" if mail else USER_AGENT


def _wait_turn(source: str, min_interval: float):
    if min_interval <= 0:
        return
    with _rate_lock:
        now = time.monotonic()
        slot = max(now, _next_slot.get(source, 0.0))
        _next_slot[source] = slot + min_interval
    delay = slot - time.monotonic()
    if delay > 0:
        _sleep(delay)


def cache_key(method: str, url: str, params: dict | None, body: bytes | None = None) -> str:
    p = urlencode(sorted((k, str(v)) for k, v in (params or {}).items() if v is not None))
    h = hashlib.sha256(f"{method.upper()} {url}?{p}".encode())
    if body:
        h.update(body)
    return h.hexdigest()


def _now():
    return datetime.now(timezone.utc)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class Response:
    """A cached-or-live response. `.json()` and `.text` work on both."""

    def __init__(self, status: int, body: bytes, content_type: str = "", url: str = "", cached: bool = False,
                 headers: dict | None = None):
        self.status_code, self.content, self.content_type, self.url, self.cached = status, body, content_type, url, cached
        self.headers = {k.lower(): v for k, v in (headers or {}).items()}  # live responses only; empty when cached

    @property
    def text(self) -> str:
        return self.content.decode("utf-8", errors="replace")

    def json(self):
        return json.loads(self.content or b"null")

    @property
    def ok(self) -> bool:
        return 200 <= self.status_code < 300


def _cache_get(key: str, allow_stale: bool) -> Response | None:
    from .. import db as dbmod
    from ..models import HttpCache

    try:
        with dbmod.SessionLocal() as s:
            row = s.get(HttpCache, key)
            if row is None:
                return None
            if not allow_stale and _aware(row.expires_at) < _now():
                return None
            return Response(row.status, row.body, row.content_type, row.url, cached=True)
    except Exception:
        return None


def _cache_put(key: str, source: str, url: str, resp: Response, ttl: timedelta):
    from .. import db as dbmod
    from ..models import HttpCache

    try:
        with dbmod.SessionLocal() as s:
            row = s.get(HttpCache, key) or HttpCache(key=key)
            row.source, row.url, row.status, row.content_type, row.body = source, url, resp.status_code, resp.content_type, resp.content
            row.fetched_at, row.expires_at = _now(), _now() + ttl
            s.merge(row)
            s.commit()
    except Exception:
        pass  # a cache failure must never break a lookup


def request(source: str, method: str, url: str, *, params: dict | None = None, headers: dict | None = None,
            data: bytes | None = None, files: dict | list | None = None, json_body=None, min_interval: float = 1.0,
            cache: bool = True, ttl_days: float | None = None, retries: int = 3, timeout: float | None = None,
            accept_status: tuple[int, ...] = (404,), local: bool = False) -> Response:
    """Make a polite request on behalf of `source`.

    Returns a Response for 2xx and for statuses in `accept_status` (404 by default, so "not found" is cacheable).
    Raises IntegrationError for anything else, Offline when offline with nothing cached.
    `local=True` marks a self-hosted service on this machine or network: offline mode does not block it.
    """
    from .. import demo

    if demo.is_demo():
        raise IntegrationError(source, "disabled in demo: the read-only demo makes no outside requests", 403)
    params = {k: v for k, v in (params or {}).items() if v is not None}
    body_for_key = data or (json.dumps(json_body, sort_keys=True).encode() if json_body is not None else None)
    key = cache_key(method, url, params, body_for_key) if (cache and files is None) else None
    if key:
        hit = _cache_get(key, allow_stale=config.offline() and not local)
        if hit is not None:
            return hit
    if config.offline() and not local:
        raise Offline(source, "offline mode is on and this request is not cached")

    hdrs = {"User-Agent": user_agent(), **(headers or {})}
    last_err = "no response"
    for attempt in range(retries + 1):
        _wait_turn(source, min_interval)
        try:
            r = client().request(method, url, params=params or None, headers=hdrs, content=data, files=files,
                                 json=json_body, timeout=timeout)
        except httpx.HTTPError as e:
            last_err = f"network error: {e.__class__.__name__}"
            if attempt < retries:
                _sleep(min(2 ** attempt, 30))
                continue
            raise IntegrationError(source, last_err) from e
        if r.status_code == 429 or r.status_code >= 500:
            last_err = f"HTTP {r.status_code}"
            if attempt < retries:
                _sleep(_retry_after(r, attempt))
                continue
            raise IntegrationError(source, last_err, r.status_code)
        if len(r.content) > MAX_BYTES:
            raise IntegrationError(source, "response too large")
        resp = Response(r.status_code, r.content, r.headers.get("content-type", ""), str(r.url), headers=dict(r.headers))
        if resp.ok or r.status_code in accept_status:
            if key:
                days = config.cache_days() if ttl_days is None else ttl_days
                ttl = timedelta(days=days if resp.ok else min(days, 1.0))
                if ttl.total_seconds() > 0:
                    _cache_put(key, source, str(r.url), resp, ttl)
            return resp
        msg = f"HTTP {r.status_code}"
        if r.status_code in (401, 403):
            msg += " (check the API key in Integrations settings)"
        raise IntegrationError(source, msg, r.status_code)
    raise IntegrationError(source, last_err)


def _retry_after(r: httpx.Response, attempt: int) -> float:
    ra = r.headers.get("retry-after")
    if ra:
        try:
            return min(float(ra), 60.0)
        except ValueError:
            pass
    return min(2 ** (attempt + 1), 30)


def get(source: str, url: str, **kw) -> Response:
    return request(source, "GET", url, **kw)


def get_json(source: str, url: str, **kw):
    r = get(source, url, **kw)
    if r.status_code == 404:
        return None
    try:
        return r.json()
    except ValueError as e:
        raise IntegrationError(source, "response was not JSON") from e


def clear_cache(source: str | None = None) -> int:
    from sqlalchemy import delete

    from .. import db as dbmod
    from ..models import HttpCache

    with dbmod.SessionLocal() as s:
        q = delete(HttpCache)
        if source:
            q = q.where(HttpCache.source == source)
        n = s.execute(q).rowcount or 0
        s.commit()
    return n
