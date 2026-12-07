"""The shared integration layer: cache, rate limits, retries, offline mode, settings, discovery API, harvest."""
import httpx
import pytest

from canon.integrations import Offline, IntegrationError, config, http, registry, service
from canon.integrations.base import ExtWork, name_to_canon, norm_doi

OA_WORK = {
    "id": "https://openalex.org/W123", "doi": "https://doi.org/10.1000/GT.1944", "title": "The Great Transformation",
    "publication_year": 1944, "type": "book", "cited_by_count": 9000,
    "authorships": [{"author": {"display_name": "Karl Polanyi"}}],
    "primary_location": {"source": {"display_name": "Farrar & Rinehart"}},
    "best_oa_location": {"pdf_url": "https://repo.example.org/gt.pdf", "version": "publishedVersion", "license": "cc-by"},
    "open_access": {"is_oa": True, "oa_url": "https://repo.example.org/gt.pdf"},
    "abstract_inverted_index": {"Markets": [0], "embedded": [1]}, "referenced_works": ["https://openalex.org/W9"],
}


def test_helpers():
    assert norm_doi("https://doi.org/10.1000/ABC.") == "10.1000/abc"
    assert norm_doi("no doi here") is None
    assert name_to_canon("Karl Polanyi") == "Polanyi, Karl"
    assert name_to_canon("Ludwig von Mises") == "von Mises, Ludwig"
    assert name_to_canon("Polanyi, Karl") == "Polanyi, Karl"


def test_registry_has_openalex():
    assert "openalex" in registry()
    assert registry()["openalex"].status() == "ready"


def test_cache_serves_repeat_requests(web):
    web.add("api.example.org", lambda r: {"n": 1})
    assert http.get_json("t", "https://api.example.org/x", params={"a": 1}) == {"n": 1}
    assert http.get_json("t", "https://api.example.org/x", params={"a": 1}) == {"n": 1}
    assert len(web.calls) == 1


def test_offline_uses_cache_only(web, monkeypatch):
    web.add("api.example.org", lambda r: {"ok": True})
    http.get_json("t", "https://api.example.org/cached")
    monkeypatch.setenv("CANON_OFFLINE", "1")
    assert http.get_json("t", "https://api.example.org/cached") == {"ok": True}
    with pytest.raises(Offline):
        http.get_json("t", "https://api.example.org/new")
    assert len(web.calls) == 1


def test_retries_429_then_succeeds(web):
    seq = iter([httpx.Response(429, headers={"retry-after": "1"}), httpx.Response(200, json={"ok": 1})])
    web.add("api.example.org", lambda r: next(seq))
    assert http.get_json("t", "https://api.example.org/r") == {"ok": 1}


def test_404_is_none_and_401_explains(web):
    web.add("api.example.org", lambda r: (404 if r.url.path == "/missing" else 401, {}))
    assert http.get_json("t", "https://api.example.org/missing") is None
    with pytest.raises(IntegrationError, match="API key"):
        http.get_json("t", "https://api.example.org/secret")


def test_contact_email_in_user_agent(web, monkeypatch):
    monkeypatch.setenv("CANON_CONTACT_EMAIL", "someone@example.org")
    web.add("api.example.org", lambda r: {"ua": r.headers["user-agent"]})
    assert "mailto:someone@example.org" in http.get_json("t", "https://api.example.org/ua")["ua"]


def test_settings_env_beats_db(monkeypatch):
    config.save({"OPENALEX_API_KEY": "from-db-1234"})
    assert config.get("OPENALEX_API_KEY") == "from-db-1234"
    monkeypatch.setenv("OPENALEX_API_KEY", "from-env")
    assert config.get("OPENALEX_API_KEY") == "from-env"
    config.save({"OPENALEX_API_KEY": None})
    monkeypatch.delenv("OPENALEX_API_KEY")
    assert config.get("OPENALEX_API_KEY") == ""


def test_disable_source(monkeypatch):
    monkeypatch.setenv("CANON_OPENALEX_ENABLED", "0")
    assert registry()["openalex"].status() == "disabled"
    assert all(s.name != "openalex" for s in service.with_capability("search"))


def test_openalex_search_parses(web):
    web.add("api.openalex.org", lambda r: {"results": [OA_WORK]})
    [w] = registry()["openalex"].search("great transformation", 5)
    assert w.title == "The Great Transformation" and w.doi == "10.1000/gt.1944" and w.year == 1944
    assert w.authors == ["Polanyi, Karl"] and w.kind == "book" and w.abstract == "Markets embedded"
    assert w.ids["openalex"] == "W123" and w.oa_url.endswith("gt.pdf")


def test_merge_by_doi_and_title():
    a = ExtWork(title="The Great Transformation", source="openalex", id="W1", doi="10.1/x", year=1944)
    b = ExtWork(title="The great transformation", source="crossref", doi="10.1/X", year=1944, venue="Beacon")
    c = ExtWork(title="The Great Transformation.", source="arxiv", id="2401.1", year=1944)
    [m] = service.merge_works([a, b, c])
    assert m.source == "crossref" and m.ids["openalex"] == "W1" and m.ids["arxiv"] == "2401.1"
    assert set(m.extra["sources"]) == {"crossref", "openalex", "arxiv"}


def test_api_integrations_and_settings(client):
    d = client.get("/api/integrations").json()
    assert any(s["name"] == "openalex" for s in d["sources"])
    r = client.put("/api/integrations/settings", json={"values": {"OPENALEX_API_KEY": "abcdefgh12345"}})
    assert r.status_code == 200
    oa = next(s for s in r.json()["sources"] if s["name"] == "openalex")
    assert oa["settings"][0]["value"].endswith("2345") and "abcdefgh" not in oa["settings"][0]["value"]
    assert client.put("/api/integrations/settings", json={"values": {"PATH": "x"}}).status_code == 400


def test_api_discover_search_reports_source_errors(client, web):
    web.add("api.openalex.org", lambda r: (500, {}))
    d = client.get("/api/discover/search", params={"q": "polanyi", "sources": "openalex"}).json()
    assert d["results"] == [] and "openalex" in d["errors"]


def test_api_discover_search(client, web):
    web.add("api.openalex.org", lambda r: {"results": [OA_WORK]})
    d = client.get("/api/discover/search", params={"q": "polanyi", "sources": "openalex"}).json()
    assert d["results"][0]["title"] == "The Great Transformation"


def test_link_cited_work(client):
    client.post("/api/ingest/sample")
    cid = 1
    r = client.put(f"/api/links/cited_work/{cid}", json={"source": "openalex", "value": "W123", "data": {"t": 1}})
    assert r.status_code == 200 and r.json()[0]["value"] == "W123"
    assert client.get(f"/api/links/cited_work/{cid}").json()[0]["data"] == {"t": 1}
    client.delete(f"/api/links/cited_work/{cid}/openalex")
    assert client.get(f"/api/links/cited_work/{cid}").json() == []


def test_harvest_text_into_bundle(client, web):
    body = b"[[page 1]]\nAs Polanyi (1944) argued, markets are embedded.\n"
    web.add("repo.example.org", lambda r: httpx.Response(200, content=body, headers={"content-type": "text/plain"}))
    r = client.post("/api/harvest", json={"thinker": "Doe, Jane", "url": "https://repo.example.org/a.txt",
                                          "title": "On embedding", "year": 2001})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["works_added"] == 1 and d["events"] >= 1
    assert client.get(f"/api/links/work/{d['work_id']}").json()[0]["source"] == "harvested_from"


def test_harvest_finds_oa_by_doi(client, web):
    web.add("api.openalex.org", lambda r: OA_WORK)
    # the keyless open-access sources are asked too; they know nothing about this work
    web.add("www.ebi.ac.uk", lambda r: {"resultList": {"result": []}})
    web.add("export.arxiv.org", lambda r: (200, b'<feed xmlns="http://www.w3.org/2005/Atom"></feed>'))
    web.add("doaj.org", lambda r: {"results": []})
    web.add("openlibrary.org", lambda r: {"docs": []})
    web.add("archive.org", lambda r: {"response": {"docs": []}})
    web.add("repo.example.org", lambda r: httpx.Response(200, content=b"%PDF-1.4 not really",
                                                          headers={"content-type": "application/pdf"}))
    r = client.post("/api/harvest", json={"thinker": "Doe, Jane", "doi": "10.1000/gt.1944"})
    # the fake PDF is unreadable, which the ingest reports as an error rather than crashing
    assert r.status_code == 200 and r.json()["errors"]


def test_harvest_rejects_non_http(client):
    assert client.post("/api/harvest", json={"thinker": "Doe, Jane", "url": "file:///etc/passwd"}).status_code == 400
