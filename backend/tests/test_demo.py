"""Public read-only demo mode (CANON_DEMO=1)."""
import pytest

from canon import demo
from canon.integrations import http as ihttp
from canon.integrations.http import IntegrationError


@pytest.fixture()
def demo_client(client, monkeypatch):
    assert client.post("/api/ingest/sample").status_code == 200  # corpus exists before demo mode is switched on
    monkeypatch.setenv("CANON_DEMO", "1")
    demo.reset_limits()
    yield client
    demo.reset_limits()


MUTATIONS = [
    ("post", "/api/ingest/sample", {}),
    ("post", "/api/ingest/folder", {"json": {"path": "/tmp"}}),
    ("post", "/api/ingest/upload", {"data": {"thinker": "Doe, Jane"}, "files": {"files": ("a.txt", b"hello")}}),
    ("patch", "/api/events/1", {"json": {"status": "confirmed"}}),
    ("delete", "/api/works/1", {}),
    ("post", "/api/thinkers/1/extract", {"json": {"use_llm": True}}),
    ("put", "/api/integrations/settings", {"json": {"values": {"CANON_CONTACT_EMAIL": "a@b.c"}}}),
    ("delete", "/api/integrations/cache", {}),
    ("post", "/api/integrations/crossref/test", {}),
    ("post", "/api/discover/oa", {"json": {"doi": "10.1/x"}}),
    ("put", "/api/links/person/1", {"json": {"source": "orcid", "value": "x"}}),
    ("post", "/api/harvest", {"json": {"thinker": "Doe, Jane", "doi": "10.1/x"}}),
    ("post", "/api/zotero/import", {"json": {}}),
    ("post", "/api/zotero/export", {"json": {}}),
]


@pytest.mark.parametrize("method,path,kw", MUTATIONS)
def test_mutations_forbidden(demo_client, method, path, kw):
    r = getattr(demo_client, method)(path, **kw)
    assert r.status_code == 403
    assert r.json() == {"detail": demo.MESSAGE}


def test_mutations_allowed_when_not_demo(client):
    assert client.post("/api/ingest/sample").status_code == 200
    assert client.get("/api/meta").json() == {"demo": False}


def test_reads_allowed(demo_client):
    assert demo_client.get("/api/meta").json() == {"demo": True}
    ts = demo_client.get("/api/thinkers").json()
    assert len(ts) == 4
    tid = ts[0]["id"]
    assert demo_client.get(f"/api/thinkers/{tid}/universe").status_code == 200
    assert demo_client.get("/api/search", params={"q": "rent"}).status_code == 200
    assert demo_client.get(f"/api/thinkers/{tid}/export?format=bibtex").status_code == 200
    assert demo_client.get("/api/ai/runs").json() == []
    assert demo_client.get("/api/health").json()["llm"]["provider"] == "none"


@pytest.mark.parametrize("path", ["/api/integrations", "/api/discover/search?q=rent", "/api/discover/doi/10.1/x",
                                  "/api/cited-works/1/candidates", "/api/persons/1/candidates", "/api/zotero/collections"])
def test_outside_and_settings_routes_blocked(demo_client, path):
    r = demo_client.get(path)
    assert r.status_code == 403
    assert "disabled in demo" in r.json()["detail"]


def test_http_layer_refuses(demo_client, web):
    with pytest.raises(IntegrationError, match="disabled in demo"):
        ihttp.get("crossref", "https://api.crossref.org/works/10.1/x")
    assert web.calls == []  # nothing left the process


def test_no_llm_in_demo(demo_client, monkeypatch):
    from canon.llm import get_provider

    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    p = get_provider()
    assert p.name == "none" and not p.available()


def test_rate_limit(demo_client, monkeypatch):
    monkeypatch.setenv("CANON_DEMO_RATE_LIMIT", "5")
    codes = [demo_client.get("/api/thinkers").status_code for _ in range(7)]
    assert codes[:5] == [200] * 5 and codes[5:] == [429, 429]
    r = demo_client.get("/api/thinkers")
    assert "retry-after" in r.headers
    # another client IP has its own budget
    assert demo_client.get("/api/thinkers", headers={"x-forwarded-for": "203.0.113.9"}).status_code == 200


def test_build_demo_db(tmp_path):
    from sqlalchemy import create_engine, text

    from canon.demo_build import build_demo_db

    out = build_demo_db(tmp_path / "d.db")
    with create_engine(f"sqlite:///{out}").connect() as c:
        assert c.execute(text("select count(*) from citation_events")).scalar() > 0
        assert c.execute(text("select count(*) from chunks_fts")).scalar() > 0
