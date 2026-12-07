"""Cross-source operations: federated search, DOI lookup, finding open-access copies.

Each source is called independently; one failing (offline, rate-limited, down) never fails the whole call.
Its error is reported next to the results instead.
"""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor

from . import registry, with_capability
from .base import ExtWork, OALink, norm_doi
from .http import IntegrationError

# preferred order when several sources describe the same work
PRIORITY = ["crossref", "openalex", "semantic_scholar", "europe_pmc", "arxiv", "datacite", "core", "doaj",
            "open_library", "internet_archive"]


def _rank(src: str) -> int:
    return PRIORITY.index(src) if src in PRIORITY else len(PRIORITY)


def _fold_title(t: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (t or "").lower()).strip()[:80]


def _run(sources, fn) -> tuple[list, dict[str, str]]:
    results, errors = [], {}
    if not sources:
        return results, errors
    with ThreadPoolExecutor(max_workers=min(8, len(sources))) as pool:
        futs = {pool.submit(fn, s): s for s in sources}
        for f, s in futs.items():
            try:
                results.append((s, f.result()))
            except IntegrationError as e:
                errors[s.name] = str(e)
            except Exception as e:  # a bug in one connector must not break the others
                errors[s.name] = f"{s.name}: {e.__class__.__name__}: {e}"
    return results, errors


def merge_works(works: list[ExtWork]) -> list[ExtWork]:
    """Merge records of the same work (same DOI, or same title and year) and union their ids."""
    merged: list[ExtWork] = []
    by_doi: dict[str, ExtWork] = {}
    by_title: dict[tuple, ExtWork] = {}
    for w in sorted(works, key=lambda w: _rank(w.source)):
        tkey = (_fold_title(w.title), w.year)
        hit = (by_doi.get(w.doi) if w.doi else None) or (by_title.get(tkey) if tkey[0] else None)
        if hit is None:
            m = ExtWork(**{**w.to_dict(), "ids": dict(w.ids), "extra": dict(w.extra)})
            m.extra.setdefault("sources", [w.source])
            merged.append(m)
            hit = m
        else:
            for k, v in w.ids.items():
                hit.ids.setdefault(k, v)
            for attr in ("doi", "abstract", "venue", "url", "oa_url", "year", "kind"):
                if not getattr(hit, attr) and getattr(w, attr):
                    setattr(hit, attr, getattr(w, attr))
            if not hit.authors and w.authors:
                hit.authors = list(w.authors)
            if w.cited_by_count is not None:
                hit.cited_by_count = max(hit.cited_by_count or 0, w.cited_by_count)
            if w.source not in hit.extra["sources"]:
                hit.extra["sources"].append(w.source)
            for k, v in w.extra.items():
                hit.extra.setdefault(k, v)
        if hit.doi:
            by_doi[hit.doi] = hit
        if tkey[0]:
            by_title[tkey] = hit
    return merged


def search(q: str, sources: list[str] | None = None, limit: int = 10) -> dict:
    cands = [s for s in with_capability("search") if not sources or s.name in sources]
    doi = norm_doi(q)
    if doi:
        r = lookup_doi(doi)
        return {"q": q, "results": [r["work"]] if r["work"] else [], "errors": r["errors"],
                "sources": r["sources"]}
    res, errors = _run(cands, lambda s: s.search(q, limit))
    works = merge_works([w for _, ws in res for w in ws])
    return {"q": q, "results": [w.to_dict() for w in works], "errors": errors, "sources": [s.name for s in cands]}


def lookup_doi(doi: str) -> dict:
    doi = norm_doi(doi) or doi
    cands = with_capability("doi")
    res, errors = _run(cands, lambda s: s.by_doi(doi))
    found = [w for _, w in res if w]
    merged = merge_works(found)
    work = merged[0] if merged else None
    verified = any(w.source in ("crossref", "datacite") for w in found)
    out = {"doi": doi, "verified": verified, "work": work.to_dict() if work else None,
           "found_in": sorted({w.source for w in found}), "errors": errors, "sources": [s.name for s in cands]}
    if work:
        out["oa"] = [l.to_dict() for l in find_oa(work)["links"]]
    return out


def find_oa(work: ExtWork) -> dict:
    """Ask every open-access source for copies of `work`. PDFs first, then by version (published first)."""
    cands = with_capability("oa")
    res, errors = _run(cands, lambda s: s.oa_links(work))
    links: list[OALink] = []
    seen = set()
    for _, ls in res:
        for l in ls or []:
            if l.url and l.url not in seen:
                seen.add(l.url)
                links.append(l)
    vorder = {"publishedVersion": 0, "acceptedVersion": 1, "submittedVersion": 2, None: 3}
    links.sort(key=lambda l: (l.kind != "pdf", vorder.get(l.version, 3)))
    return {"links": links, "errors": errors}


def graph(source: str, work_id: str, direction: str, limit: int = 50) -> dict:
    """Citations (works citing) or references (works cited) of a work, from one source."""
    src = registry().get(source)
    cap = "citations" if direction == "citations" else "references"
    if src is None or cap not in src.capabilities:
        raise IntegrationError(source, f"does not provide {cap}")
    if not src.usable():
        raise IntegrationError(source, f"is {src.status()}")
    fn = src.citations if cap == "citations" else src.references
    return {"source": source, "id": work_id, "direction": cap, "results": [w.to_dict() for w in fn(work_id, limit)]}


def search_authors(q: str, sources: list[str] | None = None, limit: int = 10) -> dict:
    cands = [s for s in with_capability("authors") if not sources or s.name in sources]
    res, errors = _run(cands, lambda s: s.search_authors(q, limit))
    return {"q": q, "results": [a.to_dict() for _, ls in res for a in ls], "errors": errors}
