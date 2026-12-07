"""GROBID (https://github.com/kermitt2/grobid): self-hosted parser that turns scholarly PDFs into TEI XML
(reference list, footnotes, in-text citation pointers). Optional; unset GROBID_URL means off.

Run it with `docker compose --profile grobid up -d grobid` and set GROBID_URL=http://localhost:8070.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone

from .. import config, http
from ..base import SettingSpec, Source

TEI_TTL_DAYS = 3650


def tei_cache_key(sha256: str) -> str:
    """HttpCache keys are 64 chars, so hash the synthetic key `grobid:{sha256}`."""
    return hashlib.sha256(f"grobid:{sha256}".encode()).hexdigest()


class Grobid(Source):
    name = "grobid"
    label = "GROBID"
    description = "Self-hosted PDF parser: references, footnotes and in-text citation pointers from scholarly PDFs."
    homepage = "https://github.com/kermitt2/grobid"
    capabilities = ("pdf_parse",)
    settings = (SettingSpec("GROBID_URL", "GROBID server URL", help="e.g. http://localhost:8070. Empty means off."),)
    min_interval = 0
    local = True

    def configured(self) -> bool:
        return bool(self.base_url())

    def base_url(self) -> str:
        return config.get("GROBID_URL").strip().rstrip("/")

    def check(self) -> dict:
        """Ping /api/isalive."""
        r = self.get(f"{self.base_url()}/api/isalive", cache=False, retries=0, timeout=5)
        return {"ok": r.ok, "detail": r.text.strip()[:80]}

    def cached_tei(self, sha256: str, session=None) -> str | None:
        """The TEI cached for a PDF, if any. Pass the caller's `session` when it already holds a write
        transaction (SQLite would lock a second session out)."""
        key = tei_cache_key(sha256)
        if session is None:
            hit = http._cache_get(key, allow_stale=True)
            return hit.text if hit is not None and hit.ok else None
        from ...models import HttpCache

        row = session.get(HttpCache, key)
        return row.body.decode("utf-8", errors="replace") if row is not None and row.status == 200 else None

    def parse_pdf(self, data: bytes, sha256: str | None = None, session=None) -> str:
        """TEI XML for a PDF. Served from the cache (keyed by the PDF's sha256) when we have parsed it before."""
        sha256 = sha256 or hashlib.sha256(data).hexdigest()
        cached = self.cached_tei(sha256, session)
        if cached:
            return cached
        r = self._post(data)
        if session is None:
            http._cache_put(tei_cache_key(sha256), self.name, "grobid:tei", r, timedelta(days=TEI_TTL_DAYS))
        else:
            from ...models import HttpCache

            session.merge(HttpCache(key=tei_cache_key(sha256), source=self.name, url="grobid:tei", status=r.status_code,
                                    content_type=r.content_type, body=r.content,
                                    expires_at=datetime.now(timezone.utc) + timedelta(days=TEI_TTL_DAYS)))
            session.flush()
        return r.text

    def _post(self, data: bytes) -> http.Response:
        # multipart via `files`; plain form values are (None, value) parts and field names may repeat
        files = [
            ("input", ("paper.pdf", data, "application/pdf")),
            ("consolidateCitations", (None, "0")),
            ("includeRawCitations", (None, "1")),
            ("teiCoordinates", (None, "ref")),
            ("teiCoordinates", (None, "biblStruct")),
            ("teiCoordinates", (None, "note")),
        ]
        return http.request(self.name, "POST", f"{self.base_url()}/api/processFulltextDocument", files=files,
                            min_interval=0, cache=False, retries=1, timeout=120, local=True)


SOURCE = Grobid()
