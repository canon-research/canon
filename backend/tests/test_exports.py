"""Bibliography exports and the ledger CSV, on the sample corpus."""
import csv
import io
import json
import re

import pytest

from canon import exports


@pytest.fixture()
def corpus(client):
    client.post("/api/ingest/sample")
    ts = client.get("/api/thinkers").json()
    return client, ts[0]["id"], ts


def _balanced(s: str) -> bool:
    s = s.replace("\\{", "").replace("\\}", "")
    depth = 0
    for c in s:
        depth += (c == "{") - (c == "}")
        if depth < 0:
            return False
    return depth == 0


def test_bibtex_held(corpus):
    c, tid, _ = corpus
    r = c.get(f"/api/thinkers/{tid}/export", params={"format": "bibtex", "scope": "held"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/x-bibtex")
    assert 'filename="' in r.headers["content-disposition"] and r.headers["content-disposition"].endswith('.bib"')
    assert _balanced(r.text)
    assert len(re.findall(r"^@\w+\{", r.text, re.M)) == len(c.get(f"/api/thinkers/{tid}/works").json())
    assert "author = {" in r.text and "year = {" in r.text


def test_bibtex_escaping_and_citekeys():
    recs = exports.assign_keys([
        exports.Record("Rent & Profit: 100% of {a} _x_", [("Müller", "Ann")], 1990, "article", "10.1/x"),
        exports.Record("Rent again", [("Müller", "Ann")], 1990),
        exports.Record("The Rent Question", [("Müller", "Ann")], 1990)])
    assert [r.key for r in recs] == ["muller1990renta", "muller1990rentb", "muller1990rentc"]
    out = exports.to_bibtex(recs)
    assert r"Rent \& Profit: 100\% of \{a\} \_x\_" in out
    assert _balanced(out) and "doi = {10.1/x}" in out


def test_ris_records(corpus):
    c, tid, _ = corpus
    r = c.get(f"/api/thinkers/{tid}/export", params={"format": "ris", "scope": "cited"})
    assert r.status_code == 200 and "research-info" in r.headers["content-type"]
    recs = [b for b in r.text.split("\r\n\r\n") if b.strip()]
    assert recs and r.text.count("TY  - ") == r.text.count("ER  - ") == len(recs)
    assert all(b.startswith("TY  - ") and "AU  - " in b and "TI  - " in b for b in recs)


def test_csljson_cited_and_person_filter(corpus):
    c, tid, _ = corpus
    allc = c.get(f"/api/thinkers/{tid}/export", params={"format": "csljson", "scope": "cited"})
    items = json.loads(allc.text)
    assert items and all(i["author"] and i["title"] and i["id"] for i in items)
    assert len({i["id"] for i in items}) == len(items)
    pid = c.get(f"/api/thinkers/{tid}/universe").json()["persons"][0]["id"]
    one = json.loads(c.get(f"/api/thinkers/{tid}/export",
                           params={"format": "csljson", "scope": "cited", "person_id": pid}).text)
    assert 0 < len(one) <= len(items)
    assert len({i["author"][0].get("family") for i in one}) == 1


def test_doi_from_external_ids(corpus):
    c, tid, _ = corpus
    wid = c.get(f"/api/thinkers/{tid}/works").json()[0]["id"]
    c.put(f"/api/links/work/{wid}", json={"source": "doi", "value": "10.1000/abc"})
    items = json.loads(c.get(f"/api/thinkers/{tid}/export", params={"format": "csljson"}).text)
    assert [i["DOI"] for i in items if "DOI" in i] == ["10.1000/abc"]


def test_export_errors(corpus):
    c, tid, _ = corpus
    assert c.get(f"/api/thinkers/{tid}/export", params={"format": "docx"}).status_code == 400
    assert c.get(f"/api/thinkers/{tid}/export", params={"scope": "x"}).status_code == 400
    assert c.get("/api/thinkers/999/export").status_code == 404


def test_ledger_csv(corpus):
    c, tid, _ = corpus
    r = c.get(f"/api/thinkers/{tid}/ledger.csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert r.headers["content-disposition"].endswith('.csv"')
    rows = list(csv.DictReader(io.StringIO(r.text)))
    assert rows and list(rows[0]) == exports.LEDGER_COLUMNS
    assert all(x["status"] != "rejected" for x in rows)
    pid = c.get(f"/api/thinkers/{tid}/universe").json()["persons"][0]
    one = list(csv.DictReader(io.StringIO(c.get(f"/api/thinkers/{tid}/ledger.csv", params={"person_id": pid["id"]}).text)))
    assert len(one) == pid["events"] and {x["person"] for x in one} == {pid["name"]}
