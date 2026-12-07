"""Download an open-access copy of a work and ingest it into an author bundle."""
from __future__ import annotations

from pathlib import Path
from urllib.parse import urlparse

from sqlalchemy.orm import Session

from .integrations import IntegrationError, service
from .integrations import http as ihttp
from .integrations.base import ExtWork, norm_doi
from .models import ExternalId, ExtractionRun
from .names import parse_name
from .store import add_work, get_thinker, new_report

OK_TYPES = ("application/pdf", "text/plain", "text/markdown")


def _fetch(url: str) -> tuple[bytes, str]:
    p = urlparse(url)
    if p.scheme not in ("http", "https"):
        raise ValueError("only http(s) URLs can be harvested")
    r = ihttp.get("harvest", url, min_interval=1.0, cache=False, accept_status=())
    ctype = r.content_type.split(";")[0].strip().lower()
    if r.content[:5] == b"%PDF-":
        if not _has_text_layer(r.content):
            raise IntegrationError("harvest", f"{url} is a scanned PDF without a text layer")
        return r.content, ".pdf"
    if ctype in ("text/plain", "text/markdown"):
        return r.content, ".txt"
    raise IntegrationError("harvest", f"{url} is not a PDF or plain text ({ctype or 'unknown type'})")


def _has_text_layer(data: bytes, sample: int = 12) -> bool:
    """True when enough sampled pages have extractable text. Image-only scans are skipped for the next copy."""
    import io

    from pypdf import PdfReader

    try:
        pages = PdfReader(io.BytesIO(data)).pages
    except Exception:
        return True  # let ingest report the problem
    n = len(pages)
    if n == 0:
        return False
    idx = sorted({min(n - 1, round(i * (n - 1) / max(1, sample - 1))) for i in range(sample)})
    with_text = sum(1 for i in idx if len((pages[i].extract_text() or "").strip()) > 20)
    return with_text >= max(1, len(idx) // 3)


def harvest_into(db: Session, thinker: str, url: str | None = None, doi: str | None = None,
                 title: str | None = None, year: int | None = None, kind: str | None = None) -> dict:
    if not parse_name(thinker):
        raise ValueError("thinker should look like 'Surname, Given'")
    doi = norm_doi(doi) if doi else None
    tried: list[str] = []
    errors: dict[str, str] = {}
    meta_title, meta_year = title, year
    if doi and not (title and year):
        info = service.lookup_doi(doi)
        if info.get("work"):
            meta_title = meta_title or info["work"]["title"]
            meta_year = meta_year or info["work"]["year"]
    urls = [url] if url else []
    if not urls:
        if not doi and not title:
            raise ValueError("give a url, a doi or a title")
        found = service.find_oa(ExtWork(title=title or meta_title or "", source="query", doi=doi, year=year))
        errors.update(found["errors"])
        urls = [l.url for l in found["links"] if l.kind in ("pdf", "text")]
        if not urls:
            raise IntegrationError("harvest", "no open-access PDF or text found" + (f" ({'; '.join(errors.values())})" if errors else ""))
    data = ext = None
    for u in urls[:8]:
        tried.append(u)
        try:
            data, ext = _fetch(u)
            break
        except IntegrationError as e:
            errors[u] = str(e)
    if data is None:
        raise IntegrationError("harvest", "could not download any copy: " + "; ".join(errors.values()))
    t = get_thinker(db, thinker)
    stem = (meta_title or Path(urlparse(tried[-1]).path).stem or "harvested")[:120]
    fname = f"{meta_year or ''} {stem}".strip() + ext
    report = new_report()
    report["thinkers"] = 1
    w = add_work(db, t, fname, data, {"title": meta_title, "year": meta_year, "kind": kind}, report)
    if w is not None:
        if doi:
            db.add(ExternalId(entity="work", entity_id=w.id, source="doi", value=doi, url=f"https://doi.org/{doi}"))
        db.add(ExternalId(entity="work", entity_id=w.id, source="harvested_from", value=tried[-1][:300], url=tried[-1]))
        db.add(ExtractionRun(thinker_id=t.id, method="rules", events=report["events"]))
    db.commit()
    return {**report, "work_id": w.id if w else None, "thinker_id": t.id, "url": tried[-1], "errors_by_url": errors}
