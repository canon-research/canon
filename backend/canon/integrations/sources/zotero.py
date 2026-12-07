"""Zotero Web API v3 (https://www.zotero.org/support/dev/web_api/v3/start): read and write a Zotero library.

Needs a key (ZOTERO_API_KEY, from zotero.org/settings/keys) and a library id (ZOTERO_LIBRARY_ID: the numeric user id
or group id; ZOTERO_LIBRARY_TYPE is `user` or `group`). With ZOTERO_LOCAL=1 it instead talks to the Zotero 7
desktop app's read-only local API (http://localhost:23119/api/, library id 0), with no key.

Library data is private, so nothing from Zotero is stored in the shared http cache (every call uses cache=False).
This source declares no discovery capabilities; `canon.zotero` does the import and export with it.
"""
from __future__ import annotations

from pathlib import Path
from urllib.parse import unquote, urlparse
from urllib.request import url2pathname

from .. import config
from .. import http as ihttp
from ..base import SettingSpec, Source
from ..http import NotConfigured, Response

API = "https://api.zotero.org"
LOCAL_API = "http://localhost:23119/api"
PAGE = 100  # Zotero's maximum page size


class Zotero(Source):
    name = "zotero"
    label = "Zotero"
    description = "Import PDFs from, and export cited works to, a Zotero library (Web API v3)."
    homepage = "https://www.zotero.org/support/dev/web_api/v3/start"
    capabilities = ()
    needs_key = True
    key_setting = "ZOTERO_API_KEY"
    min_interval = 0.3
    settings = (
        SettingSpec("ZOTERO_API_KEY", "Zotero API key", secret=True,
                    help="Create one at zotero.org/settings/keys (allow library access, and write access to export)."),
        SettingSpec("ZOTERO_LIBRARY_TYPE", "Library type", default="user", help="user or group."),
        SettingSpec("ZOTERO_LIBRARY_ID", "Library id",
                    help="Your numeric user id (shown on zotero.org/settings/keys) or the group id. Not a username."),
        SettingSpec("ZOTERO_LOCAL", "Use the Zotero 7 desktop app",
                    help="Set to 1 to read from the app's local API (read-only, no key). Turn on "
                         "'Allow other applications on this computer to communicate with Zotero' in Zotero settings."),
    )

    # ---- configuration
    def is_local(self) -> bool:
        return config.get_bool("ZOTERO_LOCAL")

    def configured(self) -> bool:
        return self.is_local() or bool(config.get("ZOTERO_API_KEY"))

    def prefix(self) -> str:
        """URL prefix of the library: .../users/<id> or .../groups/<id>."""
        if self.is_local():
            return f"{LOCAL_API}/users/0"
        lib = config.get("ZOTERO_LIBRARY_ID").strip()
        if not lib.isdigit():
            raise NotConfigured(self.name, "set ZOTERO_LIBRARY_ID to the numeric user or group id")
        kind = config.get("ZOTERO_LIBRARY_TYPE", "user").strip().lower()
        if kind not in ("user", "group"):
            raise NotConfigured(self.name, "ZOTERO_LIBRARY_TYPE must be user or group")
        return f"{API}/{kind}s/{lib}"

    def headers(self, bearer: bool = False) -> dict:
        h = {"Zotero-API-Version": "3"}
        key = config.get("ZOTERO_API_KEY")
        if key and not self.is_local():
            # File downloads redirect to storage on another host; httpx drops Authorization (but not custom
            # headers) on a cross-host redirect, so the key is sent that way there.
            if bearer:
                h["Authorization"] = f"Bearer {key}"
            else:
                h["Zotero-API-Key"] = key
        return h

    def request(self, method: str, path: str, *, params: dict | None = None, json_body=None,
                headers: dict | None = None, bearer: bool = False, accept_status: tuple[int, ...] = (404,)) -> Response:
        """One call under the library prefix. Honours Retry-After (in http) and the Backoff header (here)."""
        r = ihttp.request(self.name, method, self.prefix() + path, params=params, json_body=json_body,
                          headers={**self.headers(bearer), **(headers or {})}, cache=False,
                          min_interval=self.min_interval, accept_status=accept_status)
        backoff = r.headers.get("backoff")
        if backoff:
            try:
                ihttp._sleep(min(float(backoff), 120.0))
            except ValueError:
                pass
        return r

    def check(self) -> str:
        r = self.request("GET", "/collections", params={"limit": 1})
        return f"connected; {r.headers.get('total-results', '?')} collection(s)"

    # ---- reading
    def paged(self, path: str, start: int = 0, limit: int = PAGE, **params):
        """Yield (items, total) one page at a time from `start`; stops after a short or empty page."""
        while True:
            r = self.request("GET", path, params={**params, "start": start, "limit": min(limit, PAGE)})
            items = r.json() if r.status_code == 200 else []
            total = int(r.headers.get("total-results") or 0)
            yield items, total
            start += len(items)
            if not items or len(items) < min(limit, PAGE) or (total and start >= total):
                return

    def collections(self) -> list[dict]:
        out = []
        for items, _ in self.paged("/collections"):
            out += [{"key": c["key"], "name": c["data"]["name"], "parent": c["data"].get("parentCollection") or None,
                     "items": (c.get("meta") or {}).get("numItems", 0)} for c in items]
        return out

    def children(self, key: str) -> list[dict]:
        r = self.request("GET", f"/items/{key}/children", params={"limit": PAGE})
        return r.json() if r.status_code == 200 else []

    def download(self, key: str) -> bytes | None:
        if self.is_local():  # the app answers /file with a file:// URL on this machine, which HTTP can't follow
            r = self.request("GET", f"/items/{key}/file/view/url")
            u = urlparse(r.text.strip()) if r.status_code == 200 else None
            if not u or u.scheme != "file":
                return None
            try:
                return Path(url2pathname(unquote(u.path))).read_bytes()
            except OSError:
                return None
        r = self.request("GET", f"/items/{key}/file", bearer=True)
        return r.content if r.status_code == 200 else None


SOURCE = Zotero()
