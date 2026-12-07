"""Semantic Scholar Academic Graph API (https://api.semanticscholar.org/api-docs/graph).

Main value: citation edges with `contexts` (the citing sentences), `intents` and `isInfluential`.
Works without a key at a low shared rate; a free key (SEMANTIC_SCHOLAR_API_KEY) gives a dedicated rate.
"""
from __future__ import annotations

from .. import config
from ..base import ExtAuthor, ExtWork, SettingSpec, Source, name_to_canon, norm_doi

API = "https://api.semanticscholar.org/graph/v1"
PAPER_FIELDS = ("title,year,venue,abstract,externalIds,authors,citationCount,openAccessPdf,publicationTypes,url")
AUTHOR_FIELDS = "name,affiliations,paperCount,citationCount,externalIds,url"

KINDS = {"JournalArticle": "article", "Book": "book", "BookSection": "chapter", "Conference": "article",
         "Review": "article", "Dataset": "dataset"}
ID_KEYS = {"DOI": "doi", "ArXiv": "arxiv", "PubMed": "pmid", "CorpusId": "corpusid", "PubMedCentral": "pmcid"}


def to_work(d: dict, extra: dict | None = None) -> ExtWork:
    ext = d.get("externalIds") or {}
    ids = {ID_KEYS[k]: str(v) for k, v in ext.items() if k in ID_KEYS and k != "DOI" and v}
    types = d.get("publicationTypes") or []
    return ExtWork(
        title=d.get("title") or "", source="semantic_scholar", id=d.get("paperId"), doi=norm_doi(ext.get("DOI")),
        authors=[name_to_canon(a.get("name", "")) for a in d.get("authors") or []],
        year=d.get("year"), venue=d.get("venue") or None,
        kind=next((KINDS[t] for t in types if t in KINDS), None),
        abstract=d.get("abstract"), url=d.get("url"), cited_by_count=d.get("citationCount"),
        oa_url=(d.get("openAccessPdf") or {}).get("url") or None, ids=ids, extra=extra or {},
    )


def to_edge(row: dict, key: str) -> ExtWork:
    """A citation/reference row: {contexts, intents, isInfluential, citingPaper|citedPaper}."""
    return to_work(row.get(key) or {}, {"contexts": row.get("contexts") or [], "intents": row.get("intents") or [],
                                         "is_influential": bool(row.get("isInfluential"))})


def to_author(d: dict) -> ExtAuthor:
    aff = d.get("affiliations") or []
    orcid = (d.get("externalIds") or {}).get("ORCID")
    return ExtAuthor(name=name_to_canon(d.get("name", "")), source="semantic_scholar", id=d.get("authorId"),
                     orcid=orcid if isinstance(orcid, str) else None, affiliation=aff[0] if aff else None,
                     works_count=d.get("paperCount"), cited_by_count=d.get("citationCount"), url=d.get("url"))


class SemanticScholar(Source):
    name = "semantic_scholar"
    label = "Semantic Scholar"
    description = "Papers, authors and citation edges with citing sentences, intents and influence flags."
    homepage = "https://www.semanticscholar.org/product/api"
    capabilities = ("search", "doi", "citations", "references", "authors", "author_works")
    settings = (SettingSpec("SEMANTIC_SCHOLAR_API_KEY", "Semantic Scholar API key (optional)", secret=True,
                            help="Free at semanticscholar.org/product/api. Keyless use shares a low rate limit."),)
    min_interval = 1.1

    def _headers(self) -> dict:
        key = config.get("SEMANTIC_SCHOLAR_API_KEY")
        return {"x-api-key": key} if key else {}

    def get_json(self, url: str, **kw):
        # the keyless pool is shared and often busy: fail fast instead of stalling a federated search
        kw.setdefault("retries", 3 if config.get("SEMANTIC_SCHOLAR_API_KEY") else 1)
        return super().get_json(url, **kw)

    def _data(self, path: str, **params) -> list[dict]:
        d = self.get_json(f"{API}{path}", params=params, headers=self._headers())
        return (d or {}).get("data") or []

    def search(self, q: str, limit: int = 10) -> list[ExtWork]:
        return [to_work(r) for r in self._data("/paper/search", query=q, limit=min(limit, 100), fields=PAPER_FIELDS)]

    def by_doi(self, doi: str) -> ExtWork | None:
        d = self.get_json(f"{API}/paper/DOI:{doi}", params={"fields": PAPER_FIELDS}, headers=self._headers(),
                          ttl_days=30)
        return to_work(d) if d and d.get("paperId") else None

    def _edges(self, work_id: str, kind: str, key: str, limit: int) -> list[ExtWork]:
        fields = ",".join(["contexts", "intents", "isInfluential"] + [f"{key}.{f}" for f in PAPER_FIELDS.split(",")])
        return [to_edge(r, key) for r in self._data(f"/paper/{work_id}/{kind}", fields=fields, limit=min(limit, 1000))]

    def citations(self, work_id: str, limit: int = 50) -> list[ExtWork]:
        return self._edges(work_id, "citations", "citingPaper", limit)

    def references(self, work_id: str, limit: int = 50) -> list[ExtWork]:
        return self._edges(work_id, "references", "citedPaper", limit)

    def search_authors(self, q: str, limit: int = 10) -> list[ExtAuthor]:
        return [to_author(r) for r in self._data("/author/search", query=q, limit=min(limit, 100),
                                                 fields=AUTHOR_FIELDS)]

    def author_works(self, author_id: str, limit: int = 50) -> list[ExtWork]:
        return [to_work(r) for r in self._data(f"/author/{author_id}/papers", fields=PAPER_FIELDS,
                                               limit=min(limit, 1000))]


SOURCE = SemanticScholar()
