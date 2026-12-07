"""Crossref (https://api.crossref.org): the registration agency for most journal/book DOIs. No key needed.

The authority for "this DOI is real". CANON_CONTACT_EMAIL is sent as `mailto` to join the polite pool.
"""
from __future__ import annotations

from .. import config
from ..base import ExtWork, Source, name_to_canon, norm_doi

API = "https://api.crossref.org"

KINDS = {"journal-article": "article", "book": "book", "monograph": "book", "edited-book": "book",
         "reference-book": "book", "book-chapter": "chapter", "book-section": "chapter", "book-part": "chapter",
         "dissertation": "thesis", "posted-content": "preprint", "proceedings-article": "article",
         "report": "report", "dataset": "dataset"}


def _author(a: dict) -> str:
    fam, giv = a.get("family"), a.get("given")
    if fam:
        return f"{fam}, {giv}" if giv else fam
    return name_to_canon(a.get("name", ""))


def _year(d: dict) -> int | None:
    for k in ("issued", "published-print", "published-online", "published"):
        parts = (d.get(k) or {}).get("date-parts") or [[]]
        if parts[0] and parts[0][0]:
            return int(parts[0][0])
    return None


def to_work(d: dict) -> ExtWork:
    doi = norm_doi(d.get("DOI"))
    ids = {}
    if d.get("ISBN"):
        ids["isbn"] = d["ISBN"][0]
    return ExtWork(
        title=((d.get("title") or [""])[0] or "").strip(), source="crossref", id=doi, doi=doi,
        authors=[_author(a) for a in d.get("author") or d.get("editor") or []],
        year=_year(d), venue=(d.get("container-title") or [None])[0], kind=KINDS.get(d.get("type") or "", d.get("type")),
        abstract=d.get("abstract"), url=d.get("URL"), cited_by_count=d.get("is-referenced-by-count"), ids=ids,
        extra={"publisher": d.get("publisher"), "references_count": d.get("reference-count")},
    )


def reference_to_work(r: dict) -> ExtWork:
    """One item of the deposited `reference` array: structured (DOI, title) or an unstructured string."""
    title = r.get("article-title") or r.get("volume-title") or r.get("unstructured") or ""
    year = r.get("year")
    return ExtWork(title=title, source="crossref", doi=r.get("DOI"), authors=[r["author"]] if r.get("author") else [],
                   year=int(year) if str(year or "").isdigit() else None, venue=r.get("journal-title"),
                   extra={"key": r.get("key"), "unstructured": r.get("unstructured")})


class Crossref(Source):
    name = "crossref"
    label = "Crossref"
    description = "DOI registration authority metadata for journal articles, books and chapters; deposited reference lists."
    homepage = "https://www.crossref.org/documentation/retrieve-metadata/rest-api/"
    capabilities = ("search", "doi", "references")
    min_interval = 0.1

    def _params(self, **p) -> dict:
        mail = config.contact_email()
        if mail:
            p["mailto"] = mail
        return p

    def search(self, q: str, limit: int = 10) -> list[ExtWork]:
        d = self.get_json(f"{API}/works", params=self._params(**{"query.bibliographic": q, "rows": min(limit, 100)}))
        return [to_work(i) for i in ((d or {}).get("message") or {}).get("items") or []]

    def _work(self, doi: str) -> dict | None:
        d = self.get_json(f"{API}/works/{doi}", params=self._params(), ttl_days=30)
        return (d or {}).get("message") if d else None

    def by_doi(self, doi: str) -> ExtWork | None:
        m = self._work(doi)
        return to_work(m) if m else None

    def references(self, work_id: str, limit: int = 50) -> list[ExtWork]:
        """work_id is a DOI. Uses the reference list the publisher deposited (may be empty or closed)."""
        m = self._work(norm_doi(work_id) or work_id) or {}
        return [reference_to_work(r) for r in (m.get("reference") or [])[:limit]]


SOURCE = Crossref()
