"""CORE (https://core.ac.uk): 300M+ open-access papers and repository full texts. Free key required.

Get a key at https://core.ac.uk/services/api (free for research); set CORE_API_KEY. Sent as a Bearer token.
The free tier is small, so requests are spaced 6 seconds apart.
"""
from __future__ import annotations

from ..base import ExtWork, OALink, SettingSpec, Source, norm_doi
from .. import config
from ._util import close_title, name_to_canon, quote_phrase

API = "https://api.core.ac.uk/v3"


def to_work(d: dict) -> ExtWork:
    ids = {"core": str(d["id"])} if d.get("id") else {}
    return ExtWork(
        title=d.get("title") or "", source="core", id=str(d["id"]) if d.get("id") else None, doi=d.get("doi"),
        authors=[name_to_canon(a.get("name", "")) for a in d.get("authors") or [] if a.get("name")],
        year=d.get("yearPublished"), venue=(d.get("publisher") or None), kind=(d.get("documentType") or None),
        abstract=d.get("abstract"), url=(d.get("links") or [{}])[0].get("url") if d.get("links") else None,
        cited_by_count=d.get("citationCount"), oa_url=d.get("downloadUrl"), ids=ids)


class Core(Source):
    name = "core"
    label = "CORE"
    description = "Aggregator of open-access repositories with full texts. Needs a free API key (CORE_API_KEY)."
    homepage = "https://core.ac.uk/services/api"
    capabilities = ("search", "oa")
    needs_key = True
    key_setting = "CORE_API_KEY"
    settings = (SettingSpec("CORE_API_KEY", "CORE API key", secret=True,
                            help="Free at core.ac.uk/services/api. Sent as a Bearer token."),)
    min_interval = 6.0

    def _search(self, q: str, limit: int) -> list[dict]:
        d = self.get_json(f"{API}/search/works", params={"q": q, "limit": limit},
                          headers={"Authorization": f"Bearer {config.get('CORE_API_KEY')}"})
        return (d or {}).get("results") or []

    def search(self, q: str, limit: int = 10) -> list[ExtWork]:
        return [to_work(r) for r in self._search(q, min(limit, 100))]

    def oa_links(self, work: ExtWork) -> list[OALink]:
        doi = norm_doi(work.doi)
        if doi:
            rows = [r for r in self._search(f'doi:"{doi}"', 5) if norm_doi(r.get("doi")) == doi]
        elif work.title:
            rows = [r for r in self._search(f'title:"{quote_phrase(work.title)}"', 5)
                    if close_title(r.get("title"), work.title)]
        else:
            return []
        return [OALink(url=r["downloadUrl"], source=self.name, kind="pdf", host="CORE") for r in rows
                if r.get("downloadUrl")]


SOURCE = Core()
