"""Europe PMC (https://europepmc.org): biomedical and life-science literature, plus preprints. No key.

REST API at ebi.ac.uk/europepmc/webservices/rest. No published hard limit; requests are kept to about 5 a second.
"""
from __future__ import annotations

from ..base import ExtWork, OALink, Source, norm_doi
from ._util import initials_name, quote_phrase, year_of

API = "https://www.ebi.ac.uk/europepmc/webservices/rest"


def _authors(s: str | None) -> list[str]:
    return [initials_name(a) for a in (s or "").rstrip(".").split(", ") if a.strip()]


def to_work(d: dict) -> ExtWork:
    ids = {k: d[k] for k in ("pmid", "pmcid") if d.get(k)}
    src, eid = d.get("source"), d.get("id")
    return ExtWork(
        title=(d.get("title") or "").rstrip("."), source="europe_pmc", id=f"{src}/{eid}" if src and eid else eid,
        doi=d.get("doi"), authors=_authors(d.get("authorString")),
        year=int(d["pubYear"]) if str(d.get("pubYear") or "").isdigit() else year_of(d.get("firstPublicationDate")),
        venue=d.get("journalTitle") or (d.get("journalInfo") or {}).get("journal", {}).get("title") or d.get("journalAbbreviation"),
        kind="preprint" if src == "PPR" else "article", abstract=d.get("abstractText"),
        url=f"https://europepmc.org/article/{src}/{eid}" if src and eid else None,
        cited_by_count=d.get("citedByCount"), ids=ids,
        extra={"is_oa": d.get("isOpenAccess") == "Y", "license": d.get("license")})


def fulltext_links(d: dict) -> list[OALink]:
    out = []
    for e in (d.get("fullTextUrlList") or {}).get("fullTextUrl") or []:
        if e.get("availabilityCode") not in ("OA", "F") and (e.get("availability") or "").lower() not in ("open access", "free"):
            continue
        if not e.get("url") or e.get("documentStyle") == "doi":
            continue
        out.append(OALink(url=e["url"], source="europe_pmc", kind="pdf" if e.get("documentStyle") == "pdf" else "landing",
                          version="publishedVersion", license=d.get("license"), host=e.get("site")))
    out.sort(key=lambda l: l.kind != "pdf")
    return out


class EuropePMC(Source):
    name = "europe_pmc"
    label = "Europe PMC"
    description = "Biomedical and life-science articles, preprints and open full texts. No key."
    homepage = "https://europepmc.org/RestfulWebService"
    capabilities = ("search", "doi", "oa", "citations", "references")
    min_interval = 0.2

    def _search(self, query: str, limit: int) -> list[dict]:
        d = self.get_json(f"{API}/search", params={"query": query, "format": "json", "resultType": "core",
                                                   "pageSize": limit})
        return ((d or {}).get("resultList") or {}).get("result") or []

    def search(self, q: str, limit: int = 10) -> list[ExtWork]:
        return [to_work(r) for r in self._search(q, min(limit, 100))]

    def by_doi(self, doi: str) -> ExtWork | None:
        rows = [r for r in self._search(f'DOI:"{doi}"', 1) if norm_doi(r.get("doi")) == doi]
        return to_work(rows[0]) if rows else None

    def oa_links(self, work: ExtWork) -> list[OALink]:
        doi = norm_doi(work.doi)
        if doi:
            q = f'DOI:"{doi}"'
        elif work.ids.get("pmid"):
            q = f"EXT_ID:{work.ids['pmid']} AND SRC:MED"
        else:
            return []
        out: list[OALink] = []
        for r in self._search(q, 1)[:1]:
            out += fulltext_links(r)
        return out

    def _graph(self, work_id: str, kind: str, limit: int) -> list[dict]:
        wid = work_id if "/" in work_id else f"MED/{work_id}"
        d = self.get_json(f"{API}/{wid}/{kind}", params={"format": "json", "pageSize": min(limit, 100)}) or {}
        return (d.get(f"{kind[:-1]}List") or {}).get(kind[:-1]) or []

    def citations(self, work_id: str, limit: int = 50) -> list[ExtWork]:
        return [_ref(r) for r in self._graph(work_id, "citations", limit)]

    def references(self, work_id: str, limit: int = 50) -> list[ExtWork]:
        return [_ref(r) for r in self._graph(work_id, "references", limit)]


def _ref(r: dict) -> ExtWork:
    src, eid = r.get("source"), r.get("id")
    ids = {"pmid": eid} if src == "MED" and eid else {}
    return ExtWork(title=(r.get("title") or "").rstrip("."), source="europe_pmc",
                   id=f"{src}/{eid}" if src and eid else eid, doi=r.get("doi"), authors=_authors(r.get("authorString")),
                   year=r.get("pubYear") if isinstance(r.get("pubYear"), int) else year_of(r.get("pubYear")),
                   venue=r.get("journalAbbreviation"), cited_by_count=r.get("citedByCount"), ids=ids)


SOURCE = EuropePMC()
