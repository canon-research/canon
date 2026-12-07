"""Reading bundles: footnote bundles, assemble, acquisition, stale/rebuild, exports."""
import io
import json
import zipfile

import pytest
from sqlalchemy import select

from canon import db as dbmod
from canon import llm
from canon.models import CitationEvent, Work


@pytest.fixture()
def loaded(client):
    client.post("/api/ingest/sample")
    return client


def _event(title_like, marker):
    with dbmod.SessionLocal() as s:
        return s.scalar(select(CitationEvent.id).join(Work, Work.id == CitationEvent.work_id).where(
            Work.title.like(title_like + "%"), CitationEvent.marker == marker, CitationEvent.location == "footnote",
            CitationEvent.cited_work_id.is_not(None)))


def test_footnote_bundle_contents_and_outline(loaded):
    ev = _event("Markets as Social Institutions", "1")
    b = loaded.post("/api/bundles/from-footnote", json={"event_id": ev}).json()
    assert b["origin"] == "footnote" and b["status"] == "current" and b["assembled_at"]
    assert [s["title"] for s in b["outline"]] == ["The citing text", "What the footnote cites", "Who else cites it",
                                                  "Critiques", "Before and after 1944"]
    by_role = {}
    for i in b["items"]:
        by_role.setdefault(i["role"], []).append(i)
    assert by_role["citing"][0]["title"].startswith("Markets as Social Institutions") and by_role["citing"][0]["must"]
    cited = by_role["cited"][0]
    assert cited["kind"] == "cited_work" and cited["acquisition"] == "wanted" and cited["authors"] == "Polanyi, Karl"
    assert all(i["authors"] != "Vance, Miriam" for i in by_role["cociting"])  # other thinkers only
    assert by_role["critique"] and by_role["context"]
    assert b["counts"]["wanted"] == 1 and b["counts"]["wanted_must"] == 1
    assert b["counts_line"].startswith("Wanted · 1 (1 must) · ") and b["readings_line"] == f"Readings · 0 of {b['counts']['items']} read"
    assert b["footnote"]["marker"] == "1"
    assert loaded.post("/api/bundles/from-footnote", json={"event_id": 99999}).status_code == 404
    inl = _inline_event()
    assert loaded.post("/api/bundles/from-footnote", json={"event_id": inl}).status_code == 400


def _inline_event():
    with dbmod.SessionLocal() as s:
        return s.scalar(select(CitationEvent.id).where(CitationEvent.location == "in_text"))


def test_items_acquisition_read_and_counts(loaded):
    b = loaded.post("/api/bundles/from-footnote", json={"event_id": _event("Markets as Social Institutions", "1")}).json()
    wanted = next(i for i in b["items"] if i["acquisition"] == "wanted")
    r = loaded.patch(f"/api/bundles/{b['id']}/items/{wanted['id']}", json={"acquisition": "being_fetched"}).json()
    assert r["counts"]["being_fetched"] == 1 and r["counts"]["wanted"] == 0
    r = loaded.patch(f"/api/bundles/{b['id']}/items/{wanted['id']}", json={"acquisition": "not_found", "read": True, "note": "ask the library"}).json()
    assert r["counts"]["not_found"] == 1 and r["counts"]["read"] == 1 and "1 not found" in r["counts_line"]
    assert loaded.patch(f"/api/bundles/{b['id']}/items/{wanted['id']}", json={"acquisition": "lost"}).status_code == 400
    other = loaded.post("/api/projects", json={"name": "Other"}).json()["id"]
    assert loaded.get(f"/api/bundles/{b['id']}", headers={"X-Canon-Project": str(other)}).status_code == 404
    assert loaded.get("/api/bundles", headers={"X-Canon-Project": str(other)}).json() == []
    assert loaded.delete(f"/api/bundles/{b['id']}/items/{wanted['id']}").status_code == 200


def test_manual_bundle_assemble_and_search(loaded):
    b = loaded.post("/api/bundles", json={"name": "Rent reading", "description": "for chapter 2"}).json()
    assert b["items"] == [] and loaded.post(f"/api/bundles/{b['id']}/assemble").status_code == 400
    found = loaded.get("/api/bundles/work-search", params={"q": "ground"}).json()
    assert found and all("ground" in f["title"].lower() or "ground" in f["thinker"].lower() for f in found)
    r = loaded.post(f"/api/bundles/{b['id']}/items", json={"kind": "held_work", "work_id": found[0]["id"], "must": True}).json()
    assert r["items"][0]["acquisition"] == "arrived" and r["items"][0]["must"]
    assert loaded.post(f"/api/bundles/{b['id']}/items", json={"kind": "held_work", "work_id": found[0]["id"]}).status_code == 400
    r = loaded.post(f"/api/bundles/{b['id']}/items", json={"kind": "external", "title": "Brenner, R. 1976. Agrarian class structure", "year": 1976}).json()
    assert r["counts"]["items"] == 2 and r["counts"]["wanted"] == 1
    a = loaded.post(f"/api/bundles/{b['id']}/assemble").json()
    assert [s["title"] for s in a["outline"]] == ["Held texts", "Still to find"] and a["ai"]["method"] == "heuristic"
    assert loaded.post(f"/api/bundles/{b['id']}/items", json={"kind": "held_work", "work_id": 9999}).status_code == 404
    s = loaded.post("/api/bundles/from-search", json={"q": "enclosure"}).json()
    assert s["origin"] == "search" and s["counts"]["items"] >= 2
    assert loaded.post("/api/bundles/from-search", json={"q": "zzzqqq"}).status_code == 400
    assert loaded.patch(f"/api/bundles/{b['id']}", json={"name": "Renamed"}).json()["name"] == "Renamed"


def test_stale_and_rebuild_keep_your_marks(loaded):
    ev = _event("Markets as Social Institutions", "1")
    b = loaded.post("/api/bundles/from-footnote", json={"event_id": ev}).json()
    mine = next(i for i in b["items"] if i["role"] == "citing")
    loaded.patch(f"/api/bundles/{b['id']}/items/{mine['id']}", json={"read": True, "note": "start here"})
    loaded.post(f"/api/bundles/{b['id']}/items", json={"kind": "external", "title": "Hand-added source"})
    assert loaded.get(f"/api/bundles/{b['id']}").json()["status"] == "current"
    # a new text that cites the same work changes the corpus the bundle rests on
    files = {"files": ("new.txt", io.BytesIO(b"[[page 1]]\n\nAs Polanyi (1944, 57) argued, markets were made.[^1]\n\n[^1]: Karl Polanyi, *The Great Transformation* (New York: Farrar & Rinehart, 1944), 57.\n"), "text/plain")}
    assert loaded.post("/api/ingest/upload", data={"thinker": "Doe, Jane"}, files=files).status_code == 200
    stale = loaded.get(f"/api/bundles/{b['id']}").json()
    assert stale["status"] == "stale" and loaded.get("/api/bundles").json()[0]["status"] == "stale"
    r = loaded.post(f"/api/bundles/{b['id']}/rebuild").json()
    assert r["status"] == "current"
    titles = [i["title"] for i in r["items"]]
    assert "Hand-added source" in titles and any(i["authors"] == "Doe, Jane" for i in r["items"])
    again = next(i for i in r["items"] if i["role"] == "citing")
    assert again["read"] and again["note"] == "start here"


def test_exports(loaded):
    b = loaded.post("/api/bundles/from-footnote", json={"event_id": _event("Markets as Social Institutions", "1")}).json()
    bid = b["id"]
    md = loaded.get(f"/api/bundles/{bid}/export", params={"format": "markdown"})
    assert md.headers["content-type"].startswith("text/markdown") and ".md" in md.headers["content-disposition"]
    assert "## 1. The citing text" in md.text and "The Great Transformation" in md.text and "Wanted · 1 (1 must)" in md.text
    bib = loaded.get(f"/api/bundles/{bid}/export", params={"format": "bibtex"}).text
    assert "@misc{polanyi1944great" in bib and "author = {Polanyi, Karl}" in bib and "@article{" in bib
    z = loaded.get(f"/api/bundles/{bid}/export", params={"format": "zip"})
    zf = zipfile.ZipFile(io.BytesIO(z.content))
    names = zf.namelist()
    held = sum(1 for i in b["items"] if i["kind"] == "held_work")
    assert "reading-list.md" in names and len([n for n in names if n.endswith(".txt")]) == held
    txt = next(n for n in names if n.startswith("1-1984"))
    assert "[[page" in zf.read(txt).decode()
    assert b["export_path"].endswith(f"/{bid}/export?format=zip")
    assert loaded.get(f"/api/bundles/{bid}/export", params={"format": "pdf"}).status_code == 400


class Outliner(llm.Provider):
    name, model, bulk_model = "anthropic", "claude-opus-5-5", "claude-haiku-5-5"

    def available(self):
        return True

    def complete(self, system, prompt, bulk=True, max_tokens=4000):
        ids = [int(line.split(":")[0]) for line in prompt.splitlines() if line[:1].isdigit() and ": [" in line]
        text = json.dumps({"sections": [{"title": "Start", "items": ids[:2]}, {"title": "Then", "items": ids[2:3]}]})
        return llm.Completion(text, self.bulk_model, 500, 100)


def test_ai_outline_places_every_item(loaded):
    llm.set_provider(Outliner())
    try:
        b = loaded.post("/api/bundles/from-footnote", json={"event_id": _event("Markets as Social Institutions", "1")}).json()
    finally:
        llm.set_provider(None)
    assert [s["title"] for s in b["outline"]][:2] == ["Start", "Then"] and b["outline"][-1]["title"] == "Other"
    assert b["unplaced"] == [] and sum(len(s["items"]) for s in b["sections"]) == b["counts"]["items"]


def test_from_cohort_export_import_and_seed(loaded):
    from canon.features.bundles import seed_demo, static_paths
    from canon.features.cohorts import seed_demo as seed_cohort
    from canon.features.projects import ensure_default_project

    with dbmod.SessionLocal() as s:
        pid = ensure_default_project(s).id
        seed_cohort(s, pid)
        seed_demo(s, pid)
        s.commit()
        paths = static_paths(s, pid)
    assert len(paths) == 2
    demo = loaded.get("/api/bundles").json()[0]
    assert demo["status"] == "current" and demo["counts"]["read"] == 1 and demo["counts"]["being_fetched"] == 1
    cid = loaded.get("/api/cohorts").json()[0]["id"]
    c = loaded.post("/api/bundles/from-cohort", json={"cohort_id": cid}).json()
    assert c["origin"] == "cohort" and c["counts"]["items"] > 0
    data = loaded.get(f"/api/projects/{pid}/export").json()
    assert len(data["features"]["bundles"]["bundles"]) == 2
    imp = loaded.post("/api/projects/import", json={"data": data, "name": "Copy"}).json()
    got = loaded.get("/api/bundles", headers={"X-Canon-Project": str(imp["project"]["id"])}).json()
    assert len(got) == 2 and {g["status"] for g in got} == {"current"}
    fn = next(g for g in got if g["origin"] == "footnote")
    assert fn["counts"] == demo["counts"] and fn["origin_ref"]
