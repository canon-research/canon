"""Zotero import and export on top of the `zotero` integration source. See docs/integrations/zotero-and-mcp.md.

Import: a collection's (or the library's) top-level items that have a PDF attached become works in a thinker's bundle.
Export: a thinker's cited works are pushed into a Zotero collection, once each.
Zotero keys are recorded in `external_ids` (source "zotero") so neither direction duplicates anything.
"""
from __future__ import annotations

import re
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import exports
from .integrations import IntegrationError, NotConfigured, get_source
from .models import ExternalId, ExtractionRun, Thinker
from .names import parse_name
from .store import add_work, get_thinker, new_report

BATCH = 50  # Zotero's maximum objects per write request
KINDS = {"book": "book", "bookSection": "chapter", "journalArticle": "article", "thesis": "thesis",
         "magazineArticle": "magazine", "newspaperArticle": "magazine", "interview": "interview",
         "podcast": "podcast"}
YEAR_RE = re.compile(r"\b(1[0-9]{3}|20[0-9]{2})\b")


def source():
    """The Zotero source, or NotConfigured when it has no key (or local mode) set."""
    z = get_source("zotero")
    if not z.enabled():
        raise NotConfigured("zotero", "is disabled (CANON_ZOTERO_ENABLED=0)")
    if not z.configured():
        raise NotConfigured("zotero", "set ZOTERO_API_KEY (and ZOTERO_LIBRARY_ID) in Integrations settings")
    return z


def parse_year(date: str | None) -> int | None:
    m = YEAR_RE.search(date or "")
    return int(m.group(1)) if m else None


def pdf_attachment(children: list[dict]) -> dict | None:
    """The first stored PDF child attachment (imported_file / imported_url), as a Zotero item dict."""
    for c in children:
        d = c.get("data") or {}
        if (d.get("itemType") == "attachment" and d.get("contentType") == "application/pdf"
                and d.get("linkMode") in ("imported_file", "imported_url")):
            return c
    return None


def list_collections() -> list[dict]:
    return source().collections()


def import_items(db: Session, thinker: str, collection_key: str | None = None, limit: int | None = None,
                 start: int = 0) -> dict:
    """Import PDFs of a collection's (or the library's) top-level items into a thinker's bundle.

    `limit` caps how many new works are imported; `start` is the Zotero item offset to begin from.
    Returns a report with `next_start` when the scan stopped early (pass it back as `start` to continue).
    """
    if not parse_name(thinker):
        raise ValueError("thinker should look like 'Surname, Given'")
    z = source()
    t = get_thinker(db, thinker)
    path = f"/collections/{collection_key}/items/top" if collection_key else "/items/top"
    known = set(db.scalars(select(ExternalId.value).where(ExternalId.entity == "work", ExternalId.source == "zotero")))
    report = {**new_report(), "thinker_id": t.id, "scanned": 0, "imported": 0, "skipped_known": 0, "no_pdf": 0,
              "works": [], "next_start": None}
    pos = start
    for items, total in z.paged(path, start=start, itemType="-attachment"):
        for it in items:
            pos += 1
            d = it.get("data") or {}
            key = it.get("key") or d.get("key")
            if d.get("itemType") in ("note", "attachment") or not key:
                continue
            report["scanned"] += 1
            if key in known:
                report["skipped_known"] += 1
                continue
            if limit is not None and report["imported"] >= limit:
                report["next_start"] = pos - 1
                return _finish(db, t, report)
            att = pdf_attachment(z.children(key))
            if not att:
                report["no_pdf"] += 1
                continue
            try:
                data = z.download(att["key"])
            except IntegrationError as e:
                report["errors"].append(f"{key}: {e}")
                continue
            if not data:
                report["errors"].append(f"{key}: attached file not available (not synced?)")
                continue
            title, year = d.get("title") or None, parse_year(d.get("date"))
            fname = re.sub(r"[\\/:*?\"<>|]+", " ", f"{year or ''} {title or key}").strip()[:120] + ".pdf"
            w = add_work(db, t, fname, data, {"title": title, "year": year, "kind": KINDS.get(d.get("itemType"), "other")},
                         report)
            if w is None:
                continue  # unreadable or already held (same file); add_work reported why
            db.add(ExternalId(entity="work", entity_id=w.id, source="zotero", value=key,
                              url=f"https://www.zotero.org/items/{key}"))
            db.flush()
            known.add(key)
            report["imported"] += 1
            report["works"].append({"key": key, "work_id": w.id, "title": w.title, "year": w.year})
    return _finish(db, t, report)


def _finish(db: Session, t: Thinker, report: dict) -> dict:
    if report["imported"]:
        db.add(ExtractionRun(thinker_id=t.id, method="rules", events=report["events"]))
    db.commit()
    return report


# ---------------------------------------------------------------- export

def _key_of(v) -> str | None:
    return v if isinstance(v, str) else (v or {}).get("key")


def _results(body: dict) -> tuple[dict, dict]:
    """(success, failed) maps from a write response; Zotero's docs spell the key `success` and `successful`."""
    ok = body.get("successful") or body.get("success") or {}
    return ok, body.get("failed") or {}


def find_or_create_collection(z, name: str) -> tuple[str, bool]:
    for c in z.collections():
        if c["name"].casefold() == name.strip().casefold():
            return c["key"], False
    r = z.request("POST", "/collections", json_body=[{"name": name.strip()}],
                  headers={"Zotero-Write-Token": uuid.uuid4().hex})
    ok, failed = _results(r.json())
    key = _key_of(ok.get("0"))
    if not key:
        raise IntegrationError("zotero", f"could not create collection: {failed.get('0', {}).get('message', 'unknown error')}")
    return key, True


def zotero_item(r: exports.Record, collection_key: str) -> dict:
    """A cited work as a Zotero `document` item (the DOI goes in Extra, which every item type has)."""
    item = {"itemType": "document", "title": r.title, "tags": [], "collections": [collection_key], "relations": {},
            "creators": [({"creatorType": "author", "lastName": s, "firstName": g} if g
                          else {"creatorType": "author", "name": s}) for s, g in r.authors]}
    if r.year:
        item["date"] = str(r.year)
    if r.doi:
        item["extra"] = f"DOI: {r.doi}"
    return item


def export_cited(db: Session, thinker_id: int, collection_name: str, person_id: int | None = None) -> dict:
    """Push a thinker's cited works into a Zotero collection (created if missing); each work only once."""
    if not collection_name.strip():
        raise ValueError("collection_name is required")
    t = db.get(Thinker, thinker_id)
    if t is None:
        raise LookupError("thinker not found")
    z = source()
    if z.is_local():
        raise NotConfigured("zotero", "the local API is read-only; use an API key with write access to export")
    records = exports.cited_records(db, t, person_id)
    done = set(db.scalars(select(ExternalId.entity_id).where(ExternalId.entity == "cited_work",
                                                             ExternalId.source == "zotero")))
    todo = [r for r in records if r.entity_id not in done]
    report = {"thinker_id": t.id, "collection_name": collection_name, "collection_key": None,
              "collection_created": False, "candidates": len(records), "exported": 0,
              "skipped_known": len(records) - len(todo), "failed": [], "keys": {}}
    if not todo:
        return report
    ckey, created = find_or_create_collection(z, collection_name)
    report["collection_key"], report["collection_created"] = ckey, created
    for i in range(0, len(todo), BATCH):
        batch = todo[i:i + BATCH]
        r = z.request("POST", "/items", json_body=[zotero_item(x, ckey) for x in batch],
                      headers={"Zotero-Write-Token": uuid.uuid4().hex})
        ok, failed = _results(r.json())
        for idx, val in ok.items():
            rec, key = batch[int(idx)], _key_of(val)
            if key:
                db.add(ExternalId(entity="cited_work", entity_id=rec.entity_id, source="zotero", value=key,
                                  url=f"https://www.zotero.org/items/{key}"))
                report["keys"][rec.entity_id] = key
                report["exported"] += 1
        for idx, f in failed.items():
            report["failed"].append({"title": batch[int(idx)].title, "message": (f or {}).get("message", "failed")})
        db.commit()  # record each batch as it lands, so a later failure never causes duplicates
    return report
