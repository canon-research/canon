"""Regression tests for bugs found in review."""
from canon.extract import split_text_pages, extract


def _ada(client):
    client.post("/api/ingest/sample")
    return next(t for t in client.get("/api/thinkers").json() if t["name"] == "Okafor, Daniel")


def _events(client, tid):
    return client.get(f"/api/thinkers/{tid}").json()["events"]


def test_reject_one_of_a_pair_keeps_the_other(client):
    t = _ada(client)
    uni = client.get(f"/api/thinkers/{t['id']}/universe").json()
    north = next(p for p in uni["persons"] if p["name"].startswith("North"))
    wein = next(p for p in uni["persons"] if p["name"].startswith("Weingast"))
    led = client.get(f"/api/thinkers/{t['id']}/ledger/{north['id']}").json()
    ev = next(e for tx in led["citing_texts"] for e in tx["events"] if e["form"] == "parenthetical")
    client.patch(f"/api/events/{ev['id']}", json={"status": "rejected"})
    client.post(f"/api/thinkers/{t['id']}/extract", json={"use_llm": False})
    uni2 = client.get(f"/api/thinkers/{t['id']}/universe").json()
    assert next(p for p in uni2["persons"] if p["name"].startswith("Weingast"))["events"] == wein["events"]
    assert next(p for p in uni2["persons"] if p["name"].startswith("North"))["events"] == north["events"] - 1


def test_corrected_location_not_duplicated(client):
    t = _ada(client)
    before = _events(client, t["id"])
    uni = client.get(f"/api/thinkers/{t['id']}/universe").json()
    led = client.get(f"/api/thinkers/{t['id']}/ledger/{uni['persons'][0]['id']}").json()
    ev = led["citing_texts"][0]["events"][0]
    client.patch(f"/api/events/{ev['id']}", json={"location": "endnote"})
    client.post(f"/api/thinkers/{t['id']}/extract", json={"use_llm": False})
    assert _events(client, t["id"]) == before


def test_body_after_references_and_chapter_endnotes():
    text = """[[page 1]]
# Chapter 1
Rent was political.[^1]

Notes
1. Karl Polanyi, *The Great Transformation* (New York, 1944), 57.

References
Polanyi, Karl. 1944. *The Great Transformation*. New York: Farrar & Rinehart.

[[page 2]]
# Chapter 2
The ethic mattered (Tawney 1926), as Marx (1867) knew.[^1]

Notes
1. Max Weber, *The Protestant Ethic* (London, 1930), 54.
"""
    evs = extract(split_text_pages(text))
    names = {(e.cite.surname, e.location) for e in evs}
    assert ("Tawney", "in_text") in names and ("Marx", "in_text") in names
    assert ("Weber", "endnote") in names and ("Polanyi", "endnote") in names
    weber = next(e for e in evs if e.cite.surname == "Weber")
    assert weber.page == 2 and "ethic mattered" in weber.snippet


def test_footnote_without_separator():
    evs = extract(split_text_pages("Rent was political.[^1]\n\n[^1]: Karl Polanyi, *The Great Transformation* (1944), 57.\n"))
    assert [(e.cite.surname, e.location) for e in evs] == [("Polanyi", "footnote")]


def test_title_and_person_matching(client):
    up = lambda name, text: client.post("/api/ingest/upload", data={"thinker": name},
                                        files={"files": ("t.txt", text.encode(), "text/plain")})
    up("Tester, Pat", "Note.[^1] Other.[^2] Third.[^3]\n\n---\n\n"
       "[^1]: Adam Smith, *Capitalism and Freedom Revisited* (1962), 1.\n"
       "[^2]: Adam Smith, *Capital* (1962), 2.\n"
       "[^3]: Alan Smith, *Something Else Entirely* (1990), 3.\n")
    t = next(t for t in client.get("/api/thinkers").json() if t["name"] == "Tester, Pat")
    persons = client.get(f"/api/thinkers/{t['id']}/universe").json()["persons"]
    assert {p["name"] for p in persons} >= {"Smith, Adam", "Smith, Alan"}
    adam = next(p for p in persons if p["name"] == "Smith, Adam")
    assert adam["works_cited"] == 2
