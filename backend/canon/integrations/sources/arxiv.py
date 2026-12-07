"""arXiv (https://arxiv.org): preprints in physics, maths, CS, economics and more. No key.

Atom feed at export.arxiv.org. arXiv's terms ask for at most one request every 3 seconds.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

from ..base import ExtWork, OALink, Source, norm_doi
from ._util import close_title, name_to_canon, quote_phrase, year_of

API = "https://export.arxiv.org/api/query"
NS = {"a": "http://www.w3.org/2005/Atom", "x": "http://arxiv.org/schemas/atom"}


def _t(e: ET.Element, path: str) -> str:
    n = e.find(path, NS)
    return re.sub(r"\s+", " ", n.text).strip() if n is not None and n.text else ""


def arxiv_id(url: str) -> str:
    """'http://arxiv.org/abs/2101.00001v2' -> '2101.00001'; old ids keep their archive prefix."""
    return re.sub(r"v\d+$", "", url.split("/abs/", 1)[-1])


def parse_feed(xml: str | bytes) -> list[ExtWork]:
    root = ET.fromstring(xml)
    out = []
    for e in root.findall("a:entry", NS):
        aid = arxiv_id(_t(e, "a:id"))
        if not aid or not _t(e, "a:title"):
            continue  # arXiv reports errors as a single entry titled "Error"
        if _t(e, "a:title") == "Error":
            continue
        out.append(ExtWork(
            title=_t(e, "a:title"), source="arxiv", id=aid, doi=_t(e, "x:doi") or None,
            authors=[name_to_canon(_t(a, "a:name")) for a in e.findall("a:author", NS)],
            year=year_of(_t(e, "a:published")), venue=_t(e, "x:journal_ref") or None, kind="preprint",
            abstract=_t(e, "a:summary") or None, url=f"https://arxiv.org/abs/{aid}",
            oa_url=f"https://arxiv.org/pdf/{aid}", ids={"arxiv": aid},
            extra={"category": (e.find("x:primary_category", NS).get("term")
                                if e.find("x:primary_category", NS) is not None else None)}))
    return out


class Arxiv(Source):
    name = "arxiv"
    label = "arXiv"
    description = "Open preprint server. Free full-text PDFs. No key; one request per 3 seconds."
    homepage = "https://info.arxiv.org/help/api/"
    capabilities = ("search", "oa")
    min_interval = 3.0

    def _query(self, **params) -> list[ExtWork]:
        r = self.get(API, params=params)
        try:
            return parse_feed(r.content)
        except ET.ParseError as e:
            from ..http import IntegrationError
            raise IntegrationError(self.name, "response was not Atom XML") from e

    def search(self, q: str, limit: int = 10) -> list[ExtWork]:
        return self._query(search_query=f"all:{q}", max_results=min(limit, 50), sortBy="relevance")

    def oa_links(self, work: ExtWork) -> list[OALink]:
        doi = norm_doi(work.doi)
        aid = work.ids.get("arxiv")
        if not aid and doi and doi.startswith("10.48550/arxiv."):  # arXiv's own DataCite DOIs
            aid = doi.split("arxiv.", 1)[1]
        hits: list[ExtWork] = []
        if aid:
            hits = self._query(id_list=aid, max_results=1)
        if not hits and doi and not aid:
            hits = [w for w in self._query(search_query=f'doi:"{doi}"', max_results=3) if w.doi == doi]
        if not hits and work.title:
            hits = [w for w in self._query(search_query=f'ti:"{quote_phrase(work.title)}"', max_results=3)
                    if close_title(w.title, work.title)]
        return [OALink(url=f"https://arxiv.org/pdf/{w.id}", source=self.name, kind="pdf",
                       version="submittedVersion", host="arXiv") for w in hits[:1]]

SOURCE = Arxiv()
