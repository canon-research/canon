"""Re-read a claim: footnote parsing, work and page lookup, quotation matching, verdicts, screenshots."""
import io
import json

import pytest

from canon import llm
from canon.features.claims import logic, vision

FN = ('Ada Thornfield, "Agrarian Origins of the Market Economy: Enclosure, Rent, and the Transition Debate," '
      '*Agrarian Review* 3, no. 2 (1978): 43.')
GOOD = ("Thornfield argues that “the commodification of land, labour and money was not a spontaneous outgrowth of "
        "trade but a deliberate political project”, so the land market was political.[^1]")
BAD = ("Thornfield insists that “the commodification of land was a spontaneous outgrowth of trade that required no "
       "political project at all”.[^1]")


@pytest.fixture()
def loaded(client):
    client.post("/api/ingest/sample")
    return client


def test_parse_footnote_variants():
    p = logic.parse_footnote(FN)
    assert (p["surname"], p["given"], p["year"], p["page"]) == ("Thornfield", "Ada", 1978, "43")
    assert p["title"].startswith("Agrarian Origins")
    p = logic.parse_footnote('Karl Polanyi, *The Great Transformation* (New York: Farrar & Rinehart, 1944), 57.')
    assert (p["surname"], p["year"], p["page"], p["title"]) == ("Polanyi", 1944, "57", "The Great Transformation")
    p = logic.parse_footnote("Weber, Wirtschaft und Gesellschaft, 85-86.")
    assert p["surname"] == "Weber" and p["page"] == "85"
    # no page: the year at the end of the note is not a page
    assert logic.parse_footnote("Karl Polanyi, *The Great Transformation* (New York, 1944).")["page"] is None
    # a footnote-less passage falls back to its own (Name year, page) citation
    p = logic.parse_footnote("", "As Thornfield (1978, 49) argued, rent was political.")
    assert (p["surname"], p["year"], p["page"]) == ("Thornfield", 1978, "49")
    assert logic.parse_footnote("see the above")["surname"] is None


def test_compare_quote_exact_near_missing():
    page = 'He wrote that the "commodification of land, labour and money" was not spontaneous.\nA line-\nbreak here.'
    assert logic.compare_quote("the commodification of land, labour and money was not spontaneous", page).status == "exact"
    # curly quotes, dashes, case and whitespace do not matter; an ellipsis joins two stretches
    assert logic.compare_quote("The  commodification of land … was not spontaneous", page).status == "exact"
    m = logic.compare_quote("the commodification of land, labour and money was never spontaneous", page)
    assert m.status == "near" and 0.72 <= m.similarity < 1
    assert {"replace"} & {d["op"] for d in m.diff}
    assert logic.compare_quote("an entirely different sentence about taxation and war", page).status == "missing"


def test_accurate_quote_found_on_cited_page(loaded):
    r = loaded.post("/api/claims/check", json={"text": GOOD, "footnote": FN}).json()
    assert r["quote_status"] == "exact" and r["verdict"] == "accurate" and r["ai"]["method"] == "heuristic"
    assert r["work"]["thinker"] == "Thornfield, Ada" and r["work"]["year"] == 1978
    assert r["printed_page"] == "43" and r["page"] == 3
    assert r["parsed"]["page"] == "43" and "printed page 43" in r["resolution"]["page"]
    pg = loaded.get(f"/api/works/{r['work']['id']}/pages/{r['page']}").json()
    assert "deliberate political project" in pg["text"]


def test_misquote_is_flagged_with_a_diff(loaded):
    r = loaded.post("/api/claims/check", json={"text": BAD, "footnote": FN}).json()
    assert r["quote_status"] == "near" and r["verdict"] == "misleading"
    assert any(d["op"] != "equal" for d in r["diff"]) and r["similarity"] < 0.9
    gone = loaded.post("/api/claims/check", json={"text": 'Thornfield says "the weather in the shires was always mild and dry".', "footnote": FN}).json()
    assert gone["quote_status"] == "missing" and gone["verdict"] == "unsupported"


def test_wrong_page_is_searched_and_unheld_work_is_unchecked(loaded):
    fn = FN.replace(": 43.", ": 44.")
    r = loaded.post("/api/claims/check", json={"text": GOOD, "footnote": fn}).json()
    assert r["quote_status"] == "exact" and r["printed_page"] == "43"
    assert "actually on printed page 43" in r["resolution"]["page"]
    r = loaded.post("/api/claims/check", json={"text": 'Brenner held that "the market was a form of coercion in itself".',
                                                "footnote": 'Robert Brenner, *Merchants and Revolution* (London, 1993), 12.'}).json()
    assert r["work"] is None and r["verdict"] == "unchecked" and "not among the texts" in r["explanation"]
    # a claim with no quotation is weighed by context overlap
    r = loaded.post("/api/claims/check", json={"text": "Thornfield thinks rent made the land market a political creation.", "footnote": FN}).json()
    assert r["quote_status"] == "none" and r["verdict"] in ("partly", "unsupported")
    assert loaded.post("/api/claims/check", json={"text": " ", "footnote": ""}).status_code == 400


def test_history_scoping_and_delete(loaded):
    a = loaded.post("/api/claims/check", json={"text": GOOD, "footnote": FN}).json()
    assert [h["id"] for h in loaded.get("/api/claims").json()] == [a["id"]]
    other = loaded.post("/api/projects", json={"name": "Other"}).json()["id"]
    h = {"X-Canon-Project": str(other)}
    assert loaded.get("/api/claims", headers=h).json() == []
    assert loaded.get(f"/api/claims/{a['id']}", headers=h).status_code == 404
    # the other project holds no Thornfield, so nothing resolves there
    assert loaded.post("/api/claims/check", json={"text": GOOD, "footnote": FN}, headers=h).json()["work"] is None
    assert loaded.delete(f"/api/claims/{a['id']}").status_code == 200
    assert loaded.get("/api/claims").json() == []


class WeighingClaude(llm.Provider):
    name, model, bulk_model = "anthropic", "claude-opus-5-5", "claude-haiku-5-5"

    def __init__(self, answer):
        self.answer = answer

    def available(self):
        return True

    def complete(self, system, prompt, bulk=True, max_tokens=4000):
        return llm.Completion(self.answer, self.model, 800, 120)


def test_ai_verdict_and_bad_ai_answer(loaded):
    llm.set_provider(WeighingClaude(json.dumps({"verdict": "partly", "explanation": "The quote is right but trimmed."})))
    try:
        r = loaded.post("/api/claims/check", json={"text": GOOD, "footnote": FN}).json()
        assert r["verdict"] == "partly" and r["ai"]["method"] == "llm" and r["ai"]["cost_usd"] > 0
        assert r["quote_status"] == "exact"  # the quotation check itself is always rule-based
        llm.set_provider(WeighingClaude(json.dumps({"verdict": "dubious", "explanation": "?"})))
        r = loaded.post("/api/claims/check", json={"text": GOOD, "footnote": FN}).json()
        assert r["verdict"] == "accurate" and r["ai"]["method"] == "heuristic"
    finally:
        llm.set_provider(None)


def test_screenshot_needs_a_vision_model(loaded):
    png = ("\x89PNG\r\n\x1a\n" + "0" * 30).encode("latin-1")
    r = loaded.post("/api/claims/transcribe", files={"image": ("s.png", io.BytesIO(png), "image/png")})
    assert r.status_code == 400 and "paste the text instead" in r.json()["detail"]
    assert loaded.get("/api/claims/capabilities").json() == {"images": False}
    r = loaded.post("/api/claims/transcribe", files={"image": ("s.gif", io.BytesIO(b"GIF89a"), "image/gif")})
    assert r.status_code == 400


def test_screenshot_with_ollama_vision_model(loaded, web, monkeypatch):
    monkeypatch.setenv("CANON_LLM_PROVIDER", "ollama")
    monkeypatch.setenv("CANON_VISION_MODEL", "llava")
    seen = {}

    def chat(req):
        seen.update(json.loads(req.content))
        return {"message": {"content": json.dumps({"passage": GOOD, "footnote": FN})}, "prompt_eval_count": 10, "eval_count": 5}

    web.add("localhost", chat)
    assert loaded.get("/api/claims/capabilities").json() == {"images": True}
    r = loaded.post("/api/claims/transcribe", files={"image": ("s.png", io.BytesIO(b"\x89PNGxxxx"), "image/png")}).json()
    assert r["passage"] == GOOD and r["footnote"] == FN and r["ai"]["model"] == "llava"
    assert seen["model"] == "llava" and seen["messages"][0]["images"]
    # the transcription feeds straight into a check
    c = loaded.post("/api/claims/check", json={"text": r["passage"], "footnote": r["footnote"], "source": "image"}).json()
    assert c["source"] == "image" and c["verdict"] == "accurate"


def test_screenshot_with_claude(loaded, monkeypatch):
    llm.set_provider(WeighingClaude(""))
    monkeypatch.setattr(vision, "_anthropic", lambda prov, data, media: (
        json.dumps({"passage": GOOD, "footnote": FN}), "claude-opus-5-5", 1000, 100))
    try:
        r = loaded.post("/api/claims/transcribe", files={"image": ("s.jpg", io.BytesIO(b"\xff\xd8\xff"), "image/jpeg")}).json()
        assert r["passage"] == GOOD and r["ai"]["provider"] == "anthropic" and r["ai"]["cost_usd"] > 0
    finally:
        llm.set_provider(None)


def test_export_import_and_seed(loaded):
    from canon import db as dbmod
    from canon.features.claims import seed_demo, static_paths
    from canon.features.projects import ensure_default_project

    with dbmod.SessionLocal() as s:
        pid = ensure_default_project(s).id
        seed_demo(s, pid)
        s.commit()
        paths = static_paths(s, pid)
    hist = loaded.get("/api/claims").json()
    assert sorted(h["verdict"] for h in hist) == ["accurate", "misleading"] and len(paths) == 4
    data = loaded.get(f"/api/projects/{pid}/export").json()
    assert len(data["features"]["claims"]["checks"]) == 2
    imp = loaded.post("/api/projects/import", json={"data": data, "name": "Copy"}).json()
    got = loaded.get("/api/claims", headers={"X-Canon-Project": str(imp["project"]["id"])}).json()
    assert len(got) == 2 and all(g["work"] for g in got)
