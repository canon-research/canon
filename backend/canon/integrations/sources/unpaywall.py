"""Unpaywall (https://unpaywall.org): where a DOI can be read for free. No key, but it requires an email.

Usable only when CANON_CONTACT_EMAIL is set; the email is sent as the `email` parameter, as Unpaywall asks.
Limit: 100,000 calls a day.
"""
from __future__ import annotations

from .. import config
from ..base import ExtWork, OALink, Source, norm_doi
from ._util import name_to_canon, year_of

API = "https://api.unpaywall.org/v2"


def to_links(d: dict) -> list[OALink]:
    out = []
    for loc in d.get("oa_locations") or []:
        pdf = loc.get("url_for_pdf")
        url = pdf or loc.get("url_for_landing_page") or loc.get("url")
        if not url:
            continue
        out.append(OALink(url=url, source="unpaywall", kind="pdf" if pdf else "landing", version=loc.get("version"),
                          license=loc.get("license"),
                          host=loc.get("repository_institution") or loc.get("host_type")))
    return out


def to_work(d: dict) -> ExtWork:
    best = d.get("best_oa_location") or {}
    return ExtWork(
        title=d.get("title") or "", source="unpaywall", doi=d.get("doi"),
        authors=[name_to_canon(" ".join(filter(None, (a.get("given"), a.get("family")))))
                 for a in d.get("z_authors") or [] if isinstance(a, dict)],
        year=d.get("year") or year_of(d.get("published_date")), venue=d.get("journal_name"),
        oa_url=best.get("url_for_pdf") or best.get("url"), extra={"is_oa": d.get("is_oa")})


class Unpaywall(Source):
    name = "unpaywall"
    label = "Unpaywall"
    description = ("Finds free, legal full texts for a DOI. No key, but it needs your email in "
                   "CANON_CONTACT_EMAIL (it is sent as the `email` parameter).")
    homepage = "https://unpaywall.org/products/api"
    capabilities = ("doi", "oa")
    needs_key = True
    key_setting = "CANON_CONTACT_EMAIL"
    min_interval = 0.2

    def configured(self) -> bool:
        return bool(config.contact_email())

    def _record(self, doi: str) -> dict | None:
        return self.get_json(f"{API}/{doi}", params={"email": config.contact_email()}, ttl_days=30)

    def by_doi(self, doi: str) -> ExtWork | None:
        d = self._record(doi)
        return to_work(d) if d else None

    def oa_links(self, work: ExtWork) -> list[OALink]:
        doi = norm_doi(work.doi)
        d = self._record(doi) if doi else None
        return to_links(d) if d else []


SOURCE = Unpaywall()
