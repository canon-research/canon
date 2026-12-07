"""ORCID public API (https://pub.orcid.org/v3.0): persistent ids for researchers. No key needed for public reads.

Useful for telling apart people with the same name and for listing a person's registered works.
"""
from __future__ import annotations

from ..base import ExtAuthor, ExtWork, Source, name_to_canon, norm_doi

API = "https://pub.orcid.org/v3.0"
HEADERS = {"Accept": "application/json"}

KINDS = {"journal-article": "article", "book": "book", "book-chapter": "chapter", "dissertation-thesis": "thesis",
         "preprint": "preprint", "conference-paper": "article", "data-set": "dataset", "report": "report"}


def to_author(d: dict) -> ExtAuthor:
    orcid = d.get("orcid-id")
    fam, giv = d.get("family-names"), d.get("given-names")
    name = f"{fam}, {giv}" if fam and giv else (fam or giv or name_to_canon(d.get("credit-name") or ""))
    inst = d.get("institution-name") or []
    return ExtAuthor(name=name, source="orcid", id=orcid, orcid=orcid, affiliation=inst[0] if inst else None,
                     url=f"https://orcid.org/{orcid}" if orcid else None)


def to_work(summary: dict) -> ExtWork:
    ext = (summary.get("external-ids") or {}).get("external-id") or []
    by_type = {e.get("external-id-type"): e.get("external-id-value") for e in ext}
    ids = {k: by_type[t] for t, k in (("pmid", "pmid"), ("arxiv", "arxiv"), ("isbn", "isbn")) if by_type.get(t)}
    year = (((summary.get("publication-date") or {}).get("year")) or {}).get("value")
    return ExtWork(
        title=(((summary.get("title") or {}).get("title")) or {}).get("value") or "", source="orcid",
        id=str(summary["put-code"]) if summary.get("put-code") is not None else None, doi=norm_doi(by_type.get("doi")),
        year=int(year) if year and str(year).isdigit() else None,
        venue=((summary.get("journal-title")) or {}).get("value"), kind=KINDS.get(summary.get("type") or "", None),
        url=(summary.get("url") or {}).get("value"), ids=ids,
    )


class Orcid(Source):
    name = "orcid"
    label = "ORCID"
    description = "Researcher identifiers and self-curated work lists; disambiguates authors with the same name."
    homepage = "https://orcid.org"
    capabilities = ("authors", "author_works")
    min_interval = 0.1

    def search_authors(self, q: str, limit: int = 10) -> list[ExtAuthor]:
        d = self.get_json(f"{API}/expanded-search/", params={"q": q, "rows": min(limit, 100)}, headers=HEADERS)
        return [to_author(r) for r in (d or {}).get("expanded-result") or (d or {}).get("result") or []]

    def author_works(self, author_id: str, limit: int = 50) -> list[ExtWork]:
        d = self.get_json(f"{API}/{author_id}/works", headers=HEADERS)
        out = []
        for g in (d or {}).get("group") or []:
            sums = g.get("work-summary") or []
            if sums:
                out.append(to_work(sums[0]))
        return out[:limit]


SOURCE = Orcid()
