"""OpenCitations Index API v2 (https://api.opencitations.net/index/v2): open DOI-to-DOI citation links.

Results carry only identifiers, so works come back with a DOI and an empty title; resolve them via Crossref.
An optional free access token (OPENCITATIONS_ACCESS_TOKEN) identifies you to the service.
"""
from __future__ import annotations

import re

from .. import config
from ..base import ExtWork, SettingSpec, Source, norm_doi

API = "https://api.opencitations.net/index/v2"


def _id(field: str, scheme: str) -> str | None:
    """Pick one identifier from a space-separated 'omid:br/06 doi:10.1/x pmid:123' field."""
    m = re.search(rf"(?:^|\s){scheme}:(\S+)", field or "")
    return m.group(1) if m else None


def to_work(row: dict, side: str) -> ExtWork:
    """side is 'citing' (for citations of a work) or 'cited' (for its references)."""
    field = row.get(side) or ""
    ids = {k: v for k, v in (("omid", _id(field, "omid")), ("pmid", _id(field, "pmid"))) if v}
    year = (row.get("creation") or "")[:4]
    return ExtWork(title="", source="opencitations", doi=_id(field, "doi"), ids=ids,
                   extra={"oci": row.get("oci"), "creation": row.get("creation"), "timespan": row.get("timespan"),
                          "journal_self_citation": row.get("journal_sc") == "yes",
                          "author_self_citation": row.get("author_sc") == "yes",
                          "citation_year": int(year) if year.isdigit() else None})


class OpenCitations(Source):
    name = "opencitations"
    label = "OpenCitations"
    description = "Open DOI-to-DOI citation index (COCI/Index): who cites a DOI and what it cites."
    homepage = "https://opencitations.net"
    capabilities = ("citations", "references")
    settings = (SettingSpec("OPENCITATIONS_ACCESS_TOKEN", "OpenCitations access token (optional)", secret=True,
                            help="Free at opencitations.net/accesstoken. Keyless use works."),)
    min_interval = 0.5

    def _rows(self, kind: str, work_id: str) -> list[dict]:
        doi = norm_doi(work_id) or work_id
        token = config.get("OPENCITATIONS_ACCESS_TOKEN")
        d = self.get_json(f"{API}/{kind}/doi:{doi}", headers={"authorization": token} if token else {})
        return d if isinstance(d, list) else []

    def citations(self, work_id: str, limit: int = 50) -> list[ExtWork]:
        return [to_work(r, "citing") for r in self._rows("citations", work_id)[:limit]]

    def references(self, work_id: str, limit: int = 50) -> list[ExtWork]:
        return [to_work(r, "cited") for r in self._rows("references", work_id)[:limit]]


SOURCE = OpenCitations()
