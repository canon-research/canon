"""DOAJ (https://doaj.org): the directory of open-access journals; article search with full-text links. No key.

Uses API v4 (https://doaj.org/api/v4/). Unverified: DOAJ's docs page shows unversioned examples; /api/v4 is
what the OpenAPI spec lists, and the response shape (results[].bibjson) is the same as v3.
"""
from __future__ import annotations

from urllib.parse import quote

from ..base import ExtWork, OALink, Source, name_to_canon, norm_doi
from ._util import close_title, quote_phrase

API = "https://doaj.org/api/v4/search/articles"


def to_work(d: dict) -> ExtWork:
    b = d.get("bibjson") or {}
    doi = next((i.get("id") for i in b.get("identifier") or [] if i.get("type") == "doi"), None)
    year = b.get("year")
    links = b.get("link") or []
    pdf = next((l["url"] for l in links if (l.get("content_type") or "").upper() == "PDF" and l.get("url")), None)
    full = next((l["url"] for l in links if l.get("type") == "fulltext" and l.get("url")), None)
    return ExtWork(title=b.get("title") or "", source="doaj", id=d.get("id"), doi=doi,
                   authors=[name_to_canon(a.get("name", "")) for a in b.get("author") or [] if a.get("name")],
                   year=int(year) if str(year or "").isdigit() else None,
                   venue=(b.get("journal") or {}).get("title"), kind="article", abstract=b.get("abstract"),
                   url=f"https://doaj.org/article/{d['id']}" if d.get("id") else None, oa_url=pdf or full)


def to_links(d: dict) -> list[OALink]:
    out = []
    b = d.get("bibjson") or {}
    host = (b.get("journal") or {}).get("title")
    for l in b.get("link") or []:
        if l.get("type") != "fulltext" or not l.get("url"):
            continue
        out.append(OALink(url=l["url"], source="doaj", kind="pdf" if (l.get("content_type") or "").upper() == "PDF"
                          else "landing", version="publishedVersion", host=host))
    return out


class DOAJ(Source):
    name = "doaj"
    label = "DOAJ"
    description = "Directory of Open Access Journals: articles with free full-text links. No key."
    homepage = "https://doaj.org/api/docs"
    capabilities = ("search", "oa")
    min_interval = 0.6  # DOAJ allows 2 requests a second

    def _query(self, q: str, limit: int) -> list[dict]:
        d = self.get_json(f"{API}/{quote(q, safe='')}", params={"pageSize": limit})
        return (d or {}).get("results") or []

    def search(self, q: str, limit: int = 10) -> list[ExtWork]:
        return [to_work(r) for r in self._query(q, min(limit, 100))]

    def oa_links(self, work: ExtWork) -> list[OALink]:
        doi = norm_doi(work.doi)
        if doi:
            rows = [r for r in self._query(f'doi:"{doi}"', 3)
                    if to_work(r).doi == doi]
        elif work.title:
            rows = [r for r in self._query(f'bibjson.title:"{quote_phrase(work.title)}"', 3)
                    if close_title((r.get("bibjson") or {}).get("title"), work.title)]
        else:
            return []
        return [l for r in rows[:1] for l in to_links(r)]


SOURCE = DOAJ()
