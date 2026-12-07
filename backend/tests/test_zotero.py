"""Zotero import/export against a mocked api.zotero.org."""
import io
import json

import httpx
import pytest

from canon import zotero
from canon.integrations import config


def pdf_bytes(text="Karl Polanyi argued otherwise (Polanyi 1944, p. 3)."):
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    c.drawString(72, 700, text)
    c.save()
    return buf.getvalue()


@pytest.fixture()
def keyed(monkeypatch):
    monkeypatch.setenv("ZOTERO_API_KEY", "k3y")
    monkeypatch.setenv("ZOTERO_LIBRARY_ID", "42")
    config.invalidate()


class Lib:
    """A tiny fake Zotero library."""

    def __init__(self):
        self.items = {f"ITEM{i:04d}": {"key": f"ITEM{i:04d}", "data": {"key": f"ITEM{i:04d}", "itemType": "journalArticle",
                                                                       "title": f"Paper {i}", "date": f"{1990 + i}-05-01"}}
                      for i in range(3)}
        self.items["NOPDF000"] = {"key": "NOPDF000", "data": {"key": "NOPDF000", "itemType": "book", "title": "No file"}}
        self.collections = [{"key": "COLL0001", "data": {"name": "Reading"}, "meta": {"numItems": 4}}]
        self.posts, self.tokens, self.n = [], [], 0

    def __call__(self, r: httpx.Request):
        p = r.url.path
        assert r.headers["zotero-api-version"] == "3"
        if p.endswith("/file"):
            assert "Bearer k3y" in r.headers.get("authorization", "")
            return httpx.Response(200, content=pdf_bytes(f"unique {p}"), headers={"content-type": "application/pdf"})
        assert r.headers["zotero-api-key"] == "k3y"
        assert p.startswith("/users/42/")
        if r.method == "POST":
            self.tokens.append(r.headers["zotero-write-token"])
            body = json.loads(r.content)
            if p.endswith("/collections"):
                self.collections.append({"key": "NEWCOLL1", "data": {"name": body[0]["name"]}})
                return {"successful": {"0": {"key": "NEWCOLL1"}}, "failed": {}}
            self.posts.append(body)
            ok = {}
            for i in range(len(body)):
                self.n += 1
                ok[str(i)] = {"key": f"Z{self.n:07d}"}
            return {"successful": ok, "failed": {}}
        if p.endswith("/collections"):
            return httpx.Response(200, json=self.collections, headers={"Total-Results": "1"})
        if p.endswith("/children"):
            key = p.split("/")[-2]
            if key == "NOPDF000":
                return httpx.Response(200, json=[{"key": "N1", "data": {"itemType": "note"}}])
            return httpx.Response(200, json=[
                {"key": "LINK" + key, "data": {"itemType": "attachment", "linkMode": "linked_url", "contentType": "application/pdf"}},
                {"key": "ATT" + key, "data": {"itemType": "attachment", "linkMode": "imported_file", "contentType": "application/pdf"}}])
        if p.endswith("/items/top"):
            start, limit = int(r.url.params["start"]), int(r.url.params["limit"])
            vals = list(self.items.values())
            return httpx.Response(200, json=vals[start:start + limit], headers={"Total-Results": str(len(vals))})
        raise AssertionError(p)


@pytest.fixture()
def lib(web, keyed):
    lb = Lib()
    web.add("api.zotero.org", lb)
    return lb


def test_needs_key(client):
    z = next(s for s in client.get("/api/integrations").json()["sources"] if s["name"] == "zotero")
    assert z["status"] == "needs_key"
    assert client.get("/api/zotero/collections").status_code == 400


def test_collections(client, lib):
    r = client.get("/api/zotero/collections")
    assert r.json() == [{"key": "COLL0001", "name": "Reading", "parent": None, "items": 4}]


def test_import_and_dedupe(client, lib, monkeypatch):
    monkeypatch.setattr("canon.integrations.sources.zotero.PAGE", 2)  # force paging
    r = client.post("/api/zotero/import", json={"thinker": "Polanyi, Karl", "collection_key": "COLL0001"})
    assert r.status_code == 200, r.text
    rep = r.json()
    assert (rep["imported"], rep["no_pdf"], rep["scanned"]) == (3, 1, 4)
    works = client.get(f"/api/thinkers/{rep['thinker_id']}/works").json()
    assert sorted((w["title"], w["year"], w["kind"]) for w in works) == [
        ("Paper 0", 1990, "article"), ("Paper 1", 1991, "article"), ("Paper 2", 1992, "article")]
    link = client.get(f"/api/links/work/{works[0]['id']}").json()
    assert link[0]["source"] == "zotero" and link[0]["value"].startswith("ITEM")
    again = client.post("/api/zotero/import", json={"thinker": "Polanyi, Karl"}).json()
    assert again["imported"] == 0 and again["skipped_known"] == 3


def test_import_limit(client, lib):
    rep = client.post("/api/zotero/import", json={"thinker": "Polanyi, Karl", "limit": 1}).json()
    assert rep["imported"] == 1 and rep["next_start"] == 1


def test_backoff_respected(client, lib, web, monkeypatch):
    from canon.integrations import http

    slept = []
    monkeypatch.setattr(http, "_sleep", slept.append)
    web.add("api.zotero.org", lambda r: httpx.Response(200, json=[], headers={"Backoff": "7"}))
    client.get("/api/zotero/collections")
    assert 7.0 in slept


def test_export_creates_collection_batches_and_dedupes(client, lib):
    client.post("/api/ingest/sample")
    tid = client.get("/api/thinkers").json()[0]["id"]
    n = len(json.loads(client.get(f"/api/thinkers/{tid}/export", params={"format": "csljson", "scope": "cited"}).text))
    assert n > 0
    r = client.post("/api/zotero/export", json={"thinker_id": tid, "collection_name": "Canon cited"})
    assert r.status_code == 200, r.text
    rep = r.json()
    assert rep["collection_created"] and rep["collection_key"] == "NEWCOLL1" and rep["exported"] == n
    assert [len(b) for b in lib.posts] == [min(50, n - i) for i in range(0, n, 50)]
    item = lib.posts[0][0]
    assert item["collections"] == ["NEWCOLL1"] and item["creators"][0]["creatorType"] == "author"
    assert len(set(lib.tokens)) == len(lib.tokens) and all(len(t) == 32 for t in lib.tokens)
    posts_before = len(lib.posts)
    again = client.post("/api/zotero/export", json={"thinker_id": tid, "collection_name": "Canon cited"}).json()
    assert again["exported"] == 0 and again["skipped_known"] == n and len(lib.posts) == posts_before


def test_export_batches_of_50(client, lib, monkeypatch):
    from canon import exports

    recs = [exports.Record(f"T{i}", [("A", "B")], 2000, entity="cited_work", entity_id=i + 1) for i in range(120)]
    monkeypatch.setattr(exports, "cited_records", lambda db, t, p=None: recs)
    client.post("/api/ingest/sample")
    tid = client.get("/api/thinkers").json()[0]["id"]
    rep = client.post("/api/zotero/export", json={"thinker_id": tid, "collection_name": "Reading"}).json()
    assert rep["collection_key"] == "COLL0001" and not rep["collection_created"]  # existing, matched by name
    assert [len(b) for b in lib.posts] == [50, 50, 20] and rep["exported"] == 120


def test_local_mode_no_key(client, web, monkeypatch):
    monkeypatch.setenv("ZOTERO_LOCAL", "1")
    config.invalidate()
    seen = []

    def h(r):
        seen.append((r.url.port, r.url.path, "zotero-api-key" in r.headers))
        return httpx.Response(200, json=[], headers={"Total-Results": "0"})

    web.add("localhost", h)
    assert client.get("/api/zotero/collections").json() == []
    assert seen == [(23119, "/api/users/0/collections", False)]
    assert client.post("/api/zotero/export", json={"thinker_id": 1, "collection_name": "x"}).status_code in (400, 404)


def test_local_download_reads_file_url(client, web, monkeypatch, tmp_path):
    f = tmp_path / "a b.pdf"
    f.write_bytes(b"%PDF-x")
    monkeypatch.setenv("ZOTERO_LOCAL", "1")
    config.invalidate()
    web.add("localhost", lambda r: httpx.Response(200, text=f.as_uri()))
    from canon.integrations import get_source

    assert get_source("zotero").download("ABC") == b"%PDF-x"
