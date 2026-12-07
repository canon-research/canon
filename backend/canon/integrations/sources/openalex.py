"""OpenAlex (https://openalex.org): open catalogue of ~250M works, authors and citation links. No key needed.

A free API key (OPENALEX_API_KEY) raises the daily budget. CANON_CONTACT_EMAIL is sent as `mailto` when set.
"""
from __future__ import annotations

from .. import config
from ..base import ExtAuthor, ExtWork, OALink, SettingSpec, Source, name_to_canon, norm_doi

API = "https://api.openalex.org"
SELECT = ("id,doi,title,display_name,publication_year,type,authorships,primary_location,best_oa_location,"
          "open_access,cited_by_count,abstract_inverted_index,ids,referenced_works")

KINDS = {"article": "article", "book": "book", "book-chapter": "chapter", "dissertation": "thesis",
         "preprint": "preprint", "review": "article", "editorial": "article", "letter": "article"}


def short_id(oa_id: str | None) -> str | None:
    return oa_id.rsplit("/", 1)[-1] if oa_id else None


def abstract_from_index(inv: dict | None) -> str | None:
    if not inv:
        return None
    pos = [(i, w) for w, idxs in inv.items() for i in idxs]
    return " ".join(w for _, w in sorted(pos)) or None


def to_work(d: dict) -> ExtWork:
    loc = d.get("primary_location") or {}
    src = loc.get("source") or {}
    best = d.get("best_oa_location") or {}
    ids = {k: str(v).rsplit("/", 1)[-1] for k, v in (d.get("ids") or {}).items() if k in ("pmid", "pmcid", "mag")}
    return ExtWork(
        title=d.get("title") or d.get("display_name") or "",
        source="openalex", id=short_id(d.get("id")), doi=norm_doi(d.get("doi")),
        authors=[name_to_canon((a.get("author") or {}).get("display_name", "")) for a in d.get("authorships") or []],
        year=d.get("publication_year"), venue=src.get("display_name"), kind=KINDS.get(d.get("type") or "", d.get("type")),
        abstract=abstract_from_index(d.get("abstract_inverted_index")),
        url=d.get("id"), cited_by_count=d.get("cited_by_count"),
        oa_url=best.get("pdf_url") or (d.get("open_access") or {}).get("oa_url"), ids=ids,
        extra={"referenced_works": len(d.get("referenced_works") or []),
               "is_oa": (d.get("open_access") or {}).get("is_oa")},
    )


def to_author(d: dict) -> ExtAuthor:
    inst = (d.get("last_known_institutions") or [{}])
    return ExtAuthor(name=name_to_canon(d.get("display_name", "")), source="openalex", id=short_id(d.get("id")),
                     orcid=(d.get("orcid") or "").rsplit("/", 1)[-1] or None,
                     affiliation=(inst[0] or {}).get("display_name") if inst else None,
                     works_count=d.get("works_count"), cited_by_count=d.get("cited_by_count"), url=d.get("id"))


class OpenAlex(Source):
    name = "openalex"
    label = "OpenAlex"
    description = "Open catalogue of 250M+ scholarly works, authors and citation links."
    homepage = "https://openalex.org"
    capabilities = ("search", "doi", "citations", "references", "oa", "authors", "author_works")
    settings = (SettingSpec("OPENALEX_API_KEY", "OpenAlex API key (optional)", secret=True,
                            help="Free at openalex.org. Raises the daily limit; keyless works for normal use."),)
    min_interval = 0.15

    def _params(self, **p) -> dict:
        key = config.get("OPENALEX_API_KEY")
        mail = config.contact_email()
        if key:
            p["api_key"] = key
        if mail:
            p["mailto"] = mail
        return p

    def _list(self, path: str, **params) -> list[dict]:
        d = self.get_json(f"{API}{path}", params=self._params(**params))
        return (d or {}).get("results") or []

    def search(self, q: str, limit: int = 10) -> list[ExtWork]:
        return [to_work(r) for r in self._list("/works", search=q, select=SELECT, **{"per-page": min(limit, 50)})]

    def by_doi(self, doi: str) -> ExtWork | None:
        d = self.get_json(f"{API}/works/doi:{doi}", params=self._params(select=SELECT), ttl_days=30)
        return to_work(d) if d else None

    def work(self, work_id: str) -> dict | None:
        return self.get_json(f"{API}/works/{short_id(work_id)}", params=self._params(select=SELECT))

    def citations(self, work_id: str, limit: int = 50) -> list[ExtWork]:
        return [to_work(r) for r in self._list("/works", filter=f"cites:{short_id(work_id)}", select=SELECT,
                                               sort="cited_by_count:desc", **{"per-page": min(limit, 200)})]

    def references(self, work_id: str, limit: int = 50) -> list[ExtWork]:
        d = self.work(work_id)
        refs = [short_id(r) for r in (d or {}).get("referenced_works") or []][:limit]
        out: list[ExtWork] = []
        for i in range(0, len(refs), 50):  # OpenAlex OR-filter takes up to 100 ids
            chunk = "|".join(refs[i:i + 50])
            out += [to_work(r) for r in self._list("/works", filter=f"openalex_id:{chunk}", select=SELECT,
                                                   **{"per-page": 50})]
        return out

    def oa_links(self, work: ExtWork) -> list[OALink]:
        d = None
        if work.ids.get("openalex"):
            d = self.work(work.ids["openalex"])
        elif work.doi:
            d = self.get_json(f"{API}/works/doi:{work.doi}", params=self._params(select=SELECT), ttl_days=30)
        if not d:
            return []
        out = []
        loc = d.get("best_oa_location")
        if loc and (loc.get("pdf_url") or loc.get("landing_page_url")):
            out.append(OALink(url=loc.get("pdf_url") or loc["landing_page_url"], source=self.name,
                              kind="pdf" if loc.get("pdf_url") else "landing", version=loc.get("version"),
                              license=loc.get("license"), host=(loc.get("source") or {}).get("display_name")))
        return out

    def search_authors(self, q: str, limit: int = 10) -> list[ExtAuthor]:
        return [to_author(r) for r in self._list("/authors", search=q, **{"per-page": min(limit, 50)})]

    def author_works(self, author_id: str, limit: int = 50) -> list[ExtWork]:
        return [to_work(r) for r in self._list("/works", filter=f"author.id:{short_id(author_id)}", select=SELECT,
                                               sort="cited_by_count:desc", **{"per-page": min(limit, 200)})]


SOURCE = OpenAlex()
