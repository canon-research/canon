"""Canon as an MCP server (stdio), so AI clients can read the corpus and its citation ledgers.

Run: `python -m canon.mcp_server` or `canon-mcp`. Needs the optional extra: `pip install "canon-research[mcp]"`.
Read-only unless CANON_MCP_ALLOW_WRITES=1, which adds confirm_event, reject_event and harvest_open_access.

The tools are plain functions that open their own database session and reuse the logic behind the API routes, so
they work (and are tested) without the `mcp` package; `build_server()` registers them on the SDK's server.
Never print to stdout here: it carries the protocol.
"""
from __future__ import annotations

import functools
import os
from typing import Any, Callable, Optional

from fastapi import HTTPException
from sqlalchemy import select

from . import api, db as dbmod, exports
from .integrations import IntegrationError, service
from .integrations.base import norm_doi
from .models import CitationEvent, Person, Work
from .names import fold, parse_name

INSTRUCTIONS = ("Canon Research: a scholar's corpus of texts grouped by thinker, with page-level citation ledgers. "
                "Start with list_thinkers, then thinker_stats, citation_universe and citation_ledger. "
                "Citations are extracted by rules and may be wrong: check status and confidence.")


def _tool(fn: Callable) -> Callable:
    """Turn HTTP errors from reused route logic into plain errors the client can read."""
    @functools.wraps(fn)
    def wrapper(*a, **kw):
        try:
            return fn(*a, **kw)
        except HTTPException as e:
            raise ValueError(str(e.detail)) from None
        except IntegrationError as e:
            raise RuntimeError(str(e)) from None
    return wrapper


def writes_allowed() -> bool:
    return os.environ.get("CANON_MCP_ALLOW_WRITES", "").strip().lower() in ("1", "true", "yes", "on")


# ---------------------------------------------------------------- read tools

@_tool
def list_thinkers() -> list[dict]:
    """List thinkers (author bundles) with counts of works, citation events, cited persons and year span."""
    with dbmod.SessionLocal() as db:
        return api.thinkers(all=True, project=None, db=db)


@_tool
def thinker_stats(thinker_id: int) -> dict:
    """Totals for one thinker: works, pages, events, persons, low-confidence and unresolved events, kinds, forms."""
    with dbmod.SessionLocal() as db:
        return api.thinker_stats(thinker_id, db)


@_tool
def list_works(thinker_id: int) -> list[dict]:
    """The texts held for a thinker: id, title, year, kind, pages and citation counts."""
    with dbmod.SessionLocal() as db:
        return api.thinker_works(thinker_id, db)


@_tool
def read_page(work_id: int, page: int) -> dict:
    """The text of one 1-based file page of a held work (with its printed page number when known)."""
    with dbmod.SessionLocal() as db:
        return api.work_page(work_id, page, db)


@_tool
def search_corpus(q: str, thinker_id: Optional[int] = None, limit: int = 10) -> Any:
    """Full-text search over the held texts, optionally within one thinker's bundle. Returns page-level hits."""
    with dbmod.SessionLocal() as db:
        return api.run_search(db, q, thinker_id, None, max(1, min(limit, 100)))


@_tool
def citation_universe(thinker_id: int, top: int = 30, min_events: int = 1, year_from: Optional[int] = None,
                      year_to: Optional[int] = None, kinds: Optional[str] = None, locations: Optional[str] = None,
                      forms: Optional[str] = None, include_self: bool = False, rank: str = "events") -> dict:
    """The people a thinker cites most. Filters: kinds of citing work, locations (in_text, footnote, endnote,
    reference_list), forms (explicit, parenthetical, not_named), years of the citing work; rank by events or texts."""
    f = api.Filters(min_events=min_events, top=top, year_from=year_from, year_to=year_to, kinds=kinds,
                    locations=locations, forms=forms, self=include_self, rank=rank)
    with dbmod.SessionLocal() as db:
        return api.universe(thinker_id, f, db)


def _find_person(db, thinker_id: int, person: str) -> Person:
    """A person id, or a name ('Polanyi', 'Karl Polanyi', 'Polanyi, Karl') among those the thinker cites."""
    if str(person).strip().isdigit():
        p = db.get(Person, int(person))
        if p:
            return p
        raise ValueError(f"no person with id {person}")
    cited = db.scalars(select(Person).where(Person.id.in_(
        select(CitationEvent.person_id).join(Work, Work.id == CitationEvent.work_id)
        .where(Work.thinker_id == thinker_id, CitationEvent.person_id.is_not(None))))).all()
    parsed = parse_name(person)
    sur = fold(parsed[0]) if parsed else fold(person)
    hits = [p for p in cited if fold(p.surname) == sur]
    if parsed and parsed[1] and len(hits) > 1:
        narrowed = [p for p in hits if fold(p.given).startswith(fold(parsed[1])[:1])]
        hits = narrowed or hits
    if not hits:
        raise ValueError(f"{person!r} is not cited by thinker {thinker_id}")
    if len(hits) > 1:
        raise ValueError("ambiguous name; use a person id: " + "; ".join(f"{p.id} {p.name}" for p in hits))
    return hits[0]


@_tool
def citation_ledger(thinker_id: int, person: str) -> dict:
    """Every place a thinker cites one person (id or name): by citing text and page, with snippets, notes,
    confidence and status, plus which of that person's works are cited."""
    with dbmod.SessionLocal() as db:
        p = _find_person(db, thinker_id, person)
        return api.ledger(thinker_id, p.id, api.Filters(top=2000), db)


@_tool
def export_bibliography(thinker_id: int, format: str = "bibtex", scope: str = "held",
                        person: Optional[str] = None) -> str:
    """BibTeX, RIS or CSL-JSON (format: bibtex|ris|csljson) of a thinker's held works (scope held) or the works
    they cite (scope cited, optionally only those of one person)."""
    if format not in exports.FORMATS:
        raise ValueError(f"format must be one of {', '.join(exports.FORMATS)}")
    with dbmod.SessionLocal() as db:
        t = api.thinker_or_404(db, thinker_id)
        pid = _find_person(db, thinker_id, person).id if person else None
        return exports.export_text(db, t, format, scope, pid)


@_tool
def discover_works(q: str, limit: int = 10) -> dict:
    """Search the configured outside catalogues (OpenAlex, Crossref, ...) for works; a DOI works as the query.
    Sends the query to those services; offline mode or no configured source returns errors beside empty results."""
    return service.search(q, None, max(1, min(limit, 50)))


@_tool
def lookup_doi(doi: str) -> dict:
    """Metadata for a DOI from every configured source, whether it is verified, and open-access copies."""
    d = norm_doi(doi)
    if not d:
        raise ValueError("not a DOI")
    return service.lookup_doi(d)


READ_TOOLS = [list_thinkers, thinker_stats, list_works, read_page, search_corpus, citation_universe,
              citation_ledger, export_bibliography, discover_works, lookup_doi]


# ---------------------------------------------------------------- write tools (CANON_MCP_ALLOW_WRITES=1)

def _set_status(event_id: int, status: str) -> dict:
    with dbmod.SessionLocal() as db:
        return api.patch_event(event_id, api.EventPatch(status=status), db)


@_tool
def confirm_event(event_id: int) -> dict:
    """Mark a citation event as confirmed by a human (confidence 1.0). Needs CANON_MCP_ALLOW_WRITES=1."""
    return _set_status(event_id, "confirmed")


@_tool
def reject_event(event_id: int) -> dict:
    """Reject a citation event as wrong; it leaves every ledger. Needs CANON_MCP_ALLOW_WRITES=1."""
    return _set_status(event_id, "rejected")


@_tool
def harvest_open_access(thinker: str, doi: Optional[str] = None, url: Optional[str] = None,
                        title: Optional[str] = None, year: Optional[int] = None) -> dict:
    """Download an open-access copy (by DOI, URL or title) into the bundle of `thinker` ('Surname, Given'),
    then index and extract it. Downloads from the internet. Needs CANON_MCP_ALLOW_WRITES=1."""
    from .harvest import harvest_into

    try:
        with dbmod.SessionLocal() as db:
            return harvest_into(db, thinker, url=url, doi=doi, title=title, year=year)
    except IntegrationError:
        raise
    except ValueError as e:
        raise ValueError(str(e)) from None


WRITE_TOOLS = [confirm_event, reject_event, harvest_open_access]


# ---------------------------------------------------------------- server

def _server_class():
    """FastMCP in mcp 1.x, MCPServer in mcp 2.x."""
    try:
        from mcp.server.fastmcp import FastMCP
        return FastMCP
    except ImportError:
        from mcp.server.mcpserver import MCPServer
        return MCPServer


def build_server(allow_writes: bool | None = None):
    """A server with the read tools, plus the write tools when allowed (default: CANON_MCP_ALLOW_WRITES)."""
    try:
        cls = _server_class()
    except ImportError as e:
        raise SystemExit('The MCP SDK is not installed. Run: pip install "canon-research[mcp]"') from e
    server = cls("canon", instructions=INSTRUCTIONS)
    for fn in READ_TOOLS + (WRITE_TOOLS if (writes_allowed() if allow_writes is None else allow_writes) else []):
        server.tool()(fn)
    return server


def main():
    dbmod.init_db()
    build_server().run()  # stdio


if __name__ == "__main__":
    main()
