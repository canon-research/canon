import io


def test_sample_corpus_end_to_end(client):
    r = client.post("/api/ingest/sample").json()
    assert r["thinkers"] == 4 and r["works_added"] == 19 and not r["errors"]
    again = client.post("/api/ingest/sample").json()
    assert again["works_added"] == 0 and again["works_skipped"] == 19

    thinkers = {t["name"]: t for t in client.get("/api/thinkers").json()}
    ada = thinkers["Thornfield, Ada"]
    stats = client.get(f"/api/thinkers/{ada['id']}").json()
    assert stats["works"] == 6 and stats["events"] > 80 and stats["self_citations"] >= 1

    uni = client.get(f"/api/thinkers/{ada['id']}/universe").json()
    names = [p["name"] for p in uni["persons"]]
    assert "Polanyi, Karl" in names and "Marx, Karl" in names
    assert "Thornfield, Ada" not in names  # self-citations off by default
    with_self = client.get(f"/api/thinkers/{ada['id']}/universe?self=true").json()
    assert "Thornfield, Ada" in [p["name"] for p in with_self["persons"]]

    only_notes = client.get(f"/api/thinkers/{ada['id']}/universe?locations=footnote,endnote").json()
    assert only_notes["totals"]["events"] < uni["totals"]["events"]

    polanyi = next(p for p in uni["persons"] if p["name"] == "Polanyi, Karl")
    led = client.get(f"/api/thinkers/{ada['id']}/ledger/{polanyi['id']}").json()
    assert led["events"] == polanyi["events"]
    assert any(c["title"] == "The Great Transformation" for c in led["cited_works"])
    ev = led["citing_texts"][0]["events"][0]
    assert ev["snippet"] and 0 < ev["confidence"] <= 1

    # human correction: rejected events drop out of the universe
    client.patch(f"/api/events/{ev['id']}", json={"status": "rejected"})
    uni2 = client.get(f"/api/thinkers/{ada['id']}/universe").json()
    pol2 = next(p for p in uni2["persons"] if p["name"] == "Polanyi, Karl")
    assert pol2["events"] == polanyi["events"] - 1

    # re-extraction keeps the human decision
    client.post(f"/api/thinkers/{ada['id']}/extract", json={"use_llm": False})
    uni3 = client.get(f"/api/thinkers/{ada['id']}/universe").json()
    assert next(p for p in uni3["persons"] if p["name"] == "Polanyi, Karl")["events"] == pol2["events"]


def test_search(client):
    client.post("/api/ingest/sample")
    r = client.get("/api/search", params={"q": '"primitive accumulation"'}).json()
    assert r["total"] >= 1 and "<mark>" in r["results"][0]["snippet"]
    assert "<script" not in r["results"][0]["snippet"]
    none = client.get("/api/search", params={"q": "rent -rent"}).json()
    assert none["total"] == 0
    assert client.get("/api/search", params={"q": "***"}).json()["total"] == 0


def test_upload_pdf(client):
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    y = 720
    for line in ["Markets were embedded in society (Polanyi 1944, 57).",
                 "As Thompson (1963) showed, custom mattered."]:
        c.drawString(72, y, line)
        y -= 16
    c.drawString(72, 120, "1 Karl Polanyi, The Great Transformation (New York, 1944), 57.")
    c.drawString(300, 60, "12")
    c.showPage()
    c.save()
    r = client.post("/api/ingest/upload", data={"thinker": "Tester, Pat", "title": "A test", "year": "2020"},
                    files={"files": ("test.pdf", buf.getvalue(), "application/pdf")}).json()
    assert r["works_added"] == 1 and r["events"] >= 3, r
    t = next(t for t in client.get("/api/thinkers").json() if t["name"] == "Tester, Pat")
    names = [p["name"] for p in client.get(f"/api/thinkers/{t['id']}/universe").json()["persons"]]
    assert "Polanyi, Karl" in names and "Thompson" in names
    w = client.get(f"/api/thinkers/{t['id']}/works").json()[0]
    page = client.get(f"/api/works/{w['id']}/pages/1").json()
    assert page["printed_page"] == "12"


def test_extract_with_llm_requires_provider(client):
    client.post("/api/ingest/sample")
    assert client.post("/api/thinkers/1/extract", json={"use_llm": True}).status_code == 400


def test_llm_verification_with_fake_provider(client):
    from canon import llm

    class Fake(llm.Provider):
        name, model, bulk_model = "fake", "fake-model", "fake-bulk"

        def available(self):
            return True

        def complete(self, system, prompt, bulk=True, max_tokens=4000):
            return llm.Completion('{"checks": [], "missed": [{"person": "Hobsbawm, Eric", "year": 1962, '
                                  '"form": "not_named", "quote": "the age of revolution"}]}', "fake-bulk", 100, 20)

    llm.set_provider(Fake())
    try:
        client.post("/api/ingest/sample")
        r = client.post("/api/thinkers/2/extract", json={"use_llm": True}).json()
        assert r["llm_calls"] > 0 and r["method"] == "rules+llm"
        runs = client.get("/api/ai/runs").json()
        assert runs and runs[0]["purpose"] == "verify_extraction"
    finally:
        llm.set_provider(None)
