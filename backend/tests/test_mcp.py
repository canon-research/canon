"""MCP tool functions on the sample corpus (called directly), plus a registration smoke test."""
import pytest

from canon import mcp_server as m


@pytest.fixture()
def corpus(client):
    client.post("/api/ingest/sample")
    return client.get("/api/thinkers").json()


def test_read_tools(corpus):
    tid = corpus[0]["id"]
    assert {t["id"] for t in m.list_thinkers()} == {t["id"] for t in corpus}
    assert m.thinker_stats(tid)["works"] > 0
    works = m.list_works(tid)
    page = m.read_page(works[0]["id"], 1)
    assert page["text"]
    assert m.search_corpus("rent", tid, 5)["results"]
    u = m.citation_universe(tid, top=3, year_from=1900)
    assert 0 < len(u["persons"]) <= 3


def test_ledger_by_name_and_id(corpus):
    tid = corpus[0]["id"]
    top = m.citation_universe(tid, top=1)["persons"][0]
    by_id = m.citation_ledger(tid, str(top["id"]))
    by_name = m.citation_ledger(tid, top["name"])
    assert by_id["events"] == by_name["events"] == top["events"]
    with pytest.raises(ValueError, match="not cited"):
        m.citation_ledger(tid, "Nobodyatall")
    with pytest.raises(ValueError, match="not found"):
        m.thinker_stats(9999)


def test_export_bibliography(corpus):
    tid = corpus[0]["id"]
    assert m.export_bibliography(tid, "bibtex").startswith("@")
    assert m.export_bibliography(tid, "csljson", "cited").startswith("[")
    with pytest.raises(ValueError):
        m.export_bibliography(tid, "docx")


def test_discover_and_doi_via_mocked_web(corpus, web):
    web.add("api.openalex.org", lambda r: {"results": []})
    web.add("api.crossref.org", lambda r: (404, {}))
    assert "results" in m.discover_works("rent")
    with pytest.raises(ValueError):
        m.lookup_doi("not a doi")


def test_write_tools(corpus):
    from canon.models import CitationEvent
    from canon import db as dbmod

    with dbmod.SessionLocal() as db:
        eid = db.query(CitationEvent).first().id
    assert m.confirm_event(eid)["status"] == "confirmed"
    assert m.reject_event(eid)["status"] == "rejected"


def test_writes_gated_by_env(monkeypatch):
    pytest.importorskip("mcp")
    import asyncio

    def names(server):
        r = server.list_tools()
        r = asyncio.run(r) if asyncio.iscoroutine(r) else r
        tools = getattr(r, "tools", r)
        return {t.name for t in tools}

    ro = names(m.build_server(allow_writes=False))
    assert "citation_ledger" in ro and "confirm_event" not in ro
    monkeypatch.setenv("CANON_MCP_ALLOW_WRITES", "1")
    assert {"confirm_event", "reject_event", "harvest_open_access"} <= names(m.build_server())
