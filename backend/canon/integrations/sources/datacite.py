"""DataCite (https://api.datacite.org): DOIs for datasets, theses, preprints, Zenodo/figshare records. No key needed."""
from __future__ import annotations

from ..base import ExtWork, Source, name_to_canon, norm_doi

API = "https://api.datacite.org"

KINDS = {"Dataset": "dataset", "Text": "article", "JournalArticle": "article", "Book": "book",
         "BookChapter": "chapter", "Dissertation": "thesis", "Preprint": "preprint", "Report": "report",
         "ConferencePaper": "article", "Software": "software"}


def _creator(c: dict) -> str:
    if c.get("familyName"):
        return f"{c['familyName']}, {c['givenName']}" if c.get("givenName") else c["familyName"]
    return name_to_canon(c.get("name", ""))


def to_work(d: dict) -> ExtWork:
    a = d.get("attributes") or {}
    types = a.get("types") or {}
    gen = types.get("resourceTypeGeneral") or ""
    desc = next((x.get("description") for x in a.get("descriptions") or [] if x.get("descriptionType") == "Abstract"),
                None)
    doi = norm_doi(a.get("doi") or d.get("id"))
    return ExtWork(
        title=((a.get("titles") or [{}])[0].get("title") or "").strip(), source="datacite", id=doi, doi=doi,
        authors=[_creator(c) for c in a.get("creators") or []], year=a.get("publicationYear"),
        venue=a.get("publisher") if isinstance(a.get("publisher"), str) else (a.get("publisher") or {}).get("name"),
        kind=KINDS.get(gen, gen.lower() or None), abstract=desc, url=a.get("url"),
        cited_by_count=a.get("citationCount"),
        extra={"resource_type": gen, "client": (d.get("relationships") or {}).get("client", {}).get("data", {}).get("id")},
    )


class DataCite(Source):
    name = "datacite"
    label = "DataCite"
    description = "DOIs for datasets, theses, preprints and repository records (Zenodo, figshare, university repositories)."
    homepage = "https://datacite.org"
    capabilities = ("search", "doi")
    min_interval = 0.2

    def search(self, q: str, limit: int = 10) -> list[ExtWork]:
        d = self.get_json(f"{API}/dois", params={"query": q, "page[size]": min(limit, 100)})
        return [to_work(r) for r in (d or {}).get("data") or []]

    def by_doi(self, doi: str) -> ExtWork | None:
        d = self.get_json(f"{API}/dois/{doi}", ttl_days=30)
        return to_work(d["data"]) if d and d.get("data") else None


SOURCE = DataCite()
