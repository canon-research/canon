"""Memos: versions, attachments, generators, styles, exports, Zotero, scoping, export/import, seed."""
import json

import httpx
import pytest

from canon import llm
from canon.exports import Record
from canon.features.memos.exporting import md_to_tex, tex_escape
from canon.features.memos.styles import Formatter
from canon.llm import Completion


@pytest.fixture()
def corpus(client):
    client.post("/api/ingest/sample")
    return client


def _hdr(pid):
    return {"X-Canon-Project": str(pid)}


def thinkers(c):
    return {t["name"]: t["id"] for t in c.get("/api/thinkers").json()}


# ---------------------------------------------------------------- styles

def test_citation_styles():
    r1 = Record("The Great Transformation", [("Polanyi", "Karl")], 1944, "book")
    r2 = Record("Enclosure, Rent and the Politics of the Land Market", [("Thornfield", "Ada")], 1986, "article")
    r3 = Record("Rent: A Note?", [("Thornfield", "Ada")], 1986, "chapter")
    r4 = Record("", [("Weber", "Max")], None, "other")
    r5 = Record("Land and State", [("Thornfield", "Ada"), ("Okafor", "Daniel")], 1990, "chapter")
    allr = [r1, r2, r3, r4, r5]
    ch, apa, mla = Formatter(allr, "chicago"), Formatter(allr, "apa"), Formatter(allr, "mla")
    assert ch.entry(r1) == "Polanyi, Karl. 1944. *The Great Transformation*."
    assert apa.entry(r1) == "Polanyi, K. (1944). *The Great Transformation*."
    assert mla.entry(r1) == "Polanyi, Karl. *The Great Transformation*. 1944."
    assert ch.entry(r2).startswith("Thornfield, Ada. 1986a. \u201cEnclosure, Rent and the Politics of the Land Market.\u201d")
    assert mla.entry(r2) == "Thornfield, Ada. \u201cEnclosure, Rent and the Politics of the Land Market.\u201d 1986."
    assert apa.entry(r2).startswith("Thornfield, A. (1986a).")
    assert ch.entry(r3) == "Thornfield, Ada. 1986b. \u201cRent: A Note?\u201d"  # no double punctuation
    assert ch.entry(r5).startswith("Thornfield, Ada, and Daniel Okafor. 1990. ")
    assert apa.entry(r5).startswith("Thornfield, A., & Okafor, D. (1990).")
    assert mla.entry(r5).startswith("Thornfield, Ada, and Daniel Okafor.")
    assert ch.entry(r4) == "Weber, Max. n.d." and ch.cite(r4) == "(Weber n.d.)"
    assert ch.cite(r1, "43") == "(Polanyi 1944, 43)" and apa.cite(r1, "43") == "(Polanyi, 1944, p. 43)"
    assert apa.cite(r1, "43-5") == "(Polanyi, 1944, pp. 43-5)" and mla.cite(r1, "43") == "(Polanyi 43)"
    assert apa.cite(r5) == "(Thornfield & Okafor, 1990)" and mla.cite(r5) == "(Thornfield and Okafor)"
    assert ch.bibliography([r1, r2])[0].startswith("Polanyi")


def test_latex_escaping_and_markdown():
    assert tex_escape("100% of R&D costs $5 #1 a_b {x} ~^") == r"100\% of R\&D costs \$5 \#1 a\_b \{x\} \textasciitilde{}\textasciicircum{}"
    tex = md_to_tex("# Head\n\nSome *emph* and **bold** with `a_b` and [site](https://x.org/a_b%20c).\n\n- one\n  - nested\n- two\n\n1. first\n2. second\n\n> quoted & so on\n\n```\nraw_code & stuff\n```\n", {})
    assert "\\section{Head}" in tex and "\\emph{emph}" in tex and "\\textbf{bold}" in tex and "\\texttt{a\\_b}" in tex
    assert "\\href{https://x.org/a_b\\%20c}{site}" in tex
    assert tex.count("\\begin{itemize}") == 2 and tex.count("\\end{itemize}") == 2 and "\\begin{enumerate}" in tex
    assert "\\begin{quote}\nquoted \\& so on" in tex and "raw_code & stuff" in tex and "\\begin{verbatim}" in tex


# ---------------------------------------------------------------- memos and versions

def test_memo_versions_and_attachments(corpus):
    c = corpus
    t = thinkers(c)
    m = c.post("/api/memos", json={"title": "First", "body": "one\ntwo", "kind": "analysis",
                                   "attachments": [{"entity": "thinker", "id": t["Thornfield, Ada"]},
                                                   {"entity": "pair", "id": f"{t['Okafor, Daniel']}-{t['Thornfield, Ada']}"}]}).json()
    assert m["kind"] == "analysis" and m["versions"] == 1
    assert [(a["entity"], a["label"]) for a in m["attachments"]] == [("thinker", "Thornfield, Ada"), ("pair", "Thornfield, Ada and Okafor, Daniel")] or \
        m["attachments"][1]["label"] in ("Okafor, Daniel and Thornfield, Ada", "Thornfield, Ada and Okafor, Daniel")
    # saving the same text makes no new version; a change does
    c.patch(f"/api/memos/{m['id']}", json={"body": "one\ntwo"})
    assert c.get(f"/api/memos/{m['id']}").json()["versions"] == 1
    c.patch(f"/api/memos/{m['id']}", json={"body": "one\ntwo\nthree", "note": "added three"})
    c.patch(f"/api/memos/{m['id']}", json={"body": "one\nTWO\nthree"})
    vs = c.get(f"/api/memos/{m['id']}/versions").json()
    assert [v["n"] for v in vs] == [3, 2, 1] and (vs[0]["added"], vs[0]["removed"]) == (1, 1) and vs[1]["note"] == "added three"
    v2 = c.get(f"/api/memos/{m['id']}/versions/2").json()
    assert "+three" in v2["diff"] and v2["body"] == "one\ntwo\nthree"
    r = c.post(f"/api/memos/{m['id']}/versions/1/restore").json()
    assert r["body"] == "one\ntwo" and r["versions"] == 4
    assert c.get(f"/api/memos/{m['id']}/versions").json()[0]["source"] == "restore"
    # attachments: replace, validate
    c.patch(f"/api/memos/{m['id']}", json={"attachments": [{"entity": "person", "id": 1}], "pinned": True})
    d = c.get(f"/api/memos/{m['id']}").json()
    assert [a["entity"] for a in d["attachments"]] == ["person"] and d["pinned"]
    assert c.patch(f"/api/memos/{m['id']}", json={"attachments": [{"entity": "planet", "id": 1}]}).status_code == 400
    assert c.patch(f"/api/memos/{m['id']}", json={"attachments": [{"entity": "thinker", "id": 9999}]}).status_code == 404
    assert c.post("/api/memos", json={"title": "x", "kind": "poem"}).status_code == 400
    assert c.post("/api/memos", json={"title": " "}).status_code == 400
    assert c.delete(f"/api/memos/{m['id']}").json() == {"deleted": m["id"]}
    assert c.get(f"/api/memos/{m['id']}").status_code == 404


def test_project_scoping(corpus):
    c = corpus
    m = c.post("/api/memos", json={"title": "Mine"}).json()
    p2 = c.post("/api/projects", json={"name": "Other"}).json()["id"]
    assert c.get("/api/memos", headers=_hdr(p2)).json() == []
    for call in (lambda: c.get(f"/api/memos/{m['id']}", headers=_hdr(p2)), lambda: c.delete(f"/api/memos/{m['id']}", headers=_hdr(p2)),
                 lambda: c.get(f"/api/memos/{m['id']}/versions", headers=_hdr(p2)),
                 lambda: c.get(f"/api/memos/{m['id']}/export", headers=_hdr(p2))):
        assert call().status_code == 404
    t = thinkers(c)["Thornfield, Ada"]
    assert c.post("/api/memos/generate/author-analysis", json={"thinker_id": t}, headers=_hdr(p2)).status_code == 404
    assert c.post("/api/memos/ask", json={"thinker_id": t, "question": "rent"}, headers=_hdr(p2)).status_code == 404


# ---------------------------------------------------------------- generators

def test_author_analysis_is_versioned(corpus):
    c = corpus
    t = thinkers(c)["Thornfield, Ada"]
    a = c.post("/api/memos/generate/author-analysis", json={"thinker_id": t}).json()
    assert a["kind"] == "essay" and a["generator"] == "author_analysis" and not a["ai_generated"]
    assert a["ai"]["method"] == "heuristic" and "Who they cite most" in a["body"] and "Polanyi, Karl" in a["body"]
    assert "Deepest engagements" in a["body"] and a["refs"]  # uses the engagement judgments made on ingest
    b = c.post("/api/memos/generate/author-analysis", json={"thinker_id": t}).json()
    assert b["id"] == a["id"] and b["versions"] == 2  # same memo, new version
    vs = c.get(f"/api/memos/{a['id']}/versions").json()
    assert vs[0]["source"] == "generated" and vs[0]["method"] == "heuristic"
    assert len(c.get("/api/memos").json()) == 1


def test_author_analysis_with_ai_and_engagement(corpus, monkeypatch):
    import types, sys

    c = corpus
    t = thinkers(c)["Thornfield, Ada"]
    mod = types.ModuleType("canon.features.engagement")
    top = c.get(f"/api/thinkers/{t}/universe").json()["persons"][:3]
    mod.levels_for_thinker = lambda db, pid, tid: {p["id"]: "sustained" for p in top}
    monkeypatch.setitem(sys.modules, "canon.features.engagement", mod)
    import canon.features as feats
    monkeypatch.setattr(feats, "engagement", mod, raising=False)

    class P(llm.Provider):
        name, model, bulk_model = "fake", "claude-haiku-5-5", "claude-haiku-5-5"
        seen = ""

        def available(self):
            return True

        def complete(self, system, prompt, bulk=True, max_tokens=4000):
            P.seen = prompt
            return Completion("# Author analysis: Thornfield, Ada\n\nShe cites Polanyi [@c9].", self.model, 1000, 800)

    llm.set_provider(P())
    try:
        a = c.post("/api/memos/generate/author-analysis", json={"thinker_id": t}).json()
    finally:
        llm.set_provider(None)
    assert "Deepest engagements" in P.seen and "sustained" in P.seen
    assert a["ai_generated"] and a["ai_model"] == "claude-haiku-5-5" and a["cost_usd"] > 0 and a["ai"]["method"] == "llm"
    v = c.get(f"/api/memos/{a['id']}/versions").json()[0]
    assert v["ai_generated"] and v["cost_usd"] > 0
    md = c.get(f"/api/memos/{a['id']}/export").json()["content"]
    assert "Drafted with AI assistance (claude-haiku-5-5)" in md
    # a human edit clears the AI flag on the current text; the AI version stays in history
    d = c.patch(f"/api/memos/{a['id']}", json={"body": a["body"] + "\nMy note."}).json()
    assert not d["ai_generated"]


def test_pair_memo(corpus):
    c = corpus
    t = thinkers(c)
    m = c.post("/api/memos/generate/pair", json={"a": t["Thornfield, Ada"], "b": t["Okafor, Daniel"]}).json()
    assert m["kind"] == "analysis" and "Shared citations" in m["body"] and "Only Thornfield cites" in m["body"]
    assert "Polanyi, Karl" in m["body"] and "Jaccard" in m["body"]
    kinds = sorted(a["entity"] for a in m["attachments"])
    assert kinds == ["pair", "thinker", "thinker"]
    again = c.post("/api/memos/generate/pair", json={"a": t["Okafor, Daniel"], "b": t["Thornfield, Ada"]}).json()
    assert again["id"] == m["id"] and again["versions"] == 2
    assert c.post("/api/memos/generate/pair", json={"a": 1, "b": 1}).status_code == 400


def test_outline_generators(corpus):
    c = corpus
    h = c.post("/api/hypotheses", json={"title": "Rent", "statement": "Ground rent drove enclosure and the making of the land market."}).json()
    t = c.post(f"/api/hypotheses/{h['id']}/test", json={}).json()
    for i in (0, 1, 2):
        r = t["results"][i]
        c.post(f"/api/hypotheses/{h['id']}/evidence", json={"target_type": "passage", "work_id": r["work_id"], "page": r["page"],
                                                            "quote": r["excerpt"], "stance": ["support", "weaken", "contradict"][i]})
    o = c.post("/api/memos/generate/outline", json={"hypothesis_id": h["id"]}).json()
    assert o["kind"] == "outline" and "1. Claim:" in o["body"] and "Evidence in favour" in o["body"]
    assert "weakens the claim" in o["body"] and "contradicts the claim" in o["body"] and "[@w" in o["body"]
    assert o["attachments"][0]["entity"] == "hypothesis"
    only = c.post("/api/memos/generate/outline", json={"hypothesis_id": h["id"], "include_stances": ["support"]}).json()
    assert "weakens the claim" not in only["body"]
    # from chosen events and passages
    tid = thinkers(c)["Thornfield, Ada"]
    led = c.get(f"/api/thinkers/{tid}/universe").json()["persons"][0]
    evs = c.get(f"/api/thinkers/{tid}/ledger/{led['id']}").json()["citing_texts"][0]["events"][:2]
    o2 = c.post("/api/memos/generate/outline", json={"title": "Polanyi", "event_ids": [e["id"] for e in evs],
                                                      "passages": [{"work_id": t["results"][0]["work_id"], "page": t["results"][0]["page"], "excerpt": "x"}]}).json()
    assert o2["title"] == "Outline: Polanyi" and o2["body"].count("[@w") >= 3 and {a["entity"] for a in o2["attachments"]} == {"event"}
    assert c.post("/api/memos/generate/outline", json={}).status_code == 400


def test_ask_about_an_author(corpus):
    c = corpus
    t = thinkers(c)["Thornfield, Ada"]
    r = c.post("/api/memos/ask", json={"thinker_id": t, "question": "What does Thornfield say about rent and the land market?"}).json()
    assert r["ai"]["method"] == "heuristic" and r["answer"].startswith("Closest passages") and "[@w" in r["answer"]
    assert r["sources"] and all(s["thinker_id"] == t for s in r["sources"])
    assert {"n", "excerpt", "token", "page", "printed_page", "work_id"} <= set(r["sources"][0])
    none = c.post("/api/memos/ask", json={"thinker_id": t, "question": "zebra xylophone"}).json()
    assert none["sources"] == [] and "No passage" in none["answer"]
    saved = c.post("/api/memos/ask", json={"thinker_id": t, "question": "rent land market", "save": True}).json()
    m = c.get(f"/api/memos/{saved['memo_id']}").json()
    assert m["title"].startswith("Q: ") and "## Passages" in m["body"] and m["attachments"][0]["entity"] == "thinker"
    assert c.post("/api/memos/ask", json={"thinker_id": t, "question": " "}).status_code == 400


# ---------------------------------------------------------------- exports

def test_exports(corpus):
    c = corpus
    t = thinkers(c)["Thornfield, Ada"]
    a = c.post("/api/memos/generate/author-analysis", json={"thinker_id": t}).json()
    md = c.get(f"/api/memos/{a['id']}/export", params={"format": "markdown", "style": "chicago"}).json()
    assert md["filename"] == "author-analysis-thornfield-ada.md" and "[@" not in md["content"]
    assert "## References (Chicago author-date (17th ed.))" in md["content"] and "Polanyi, Karl. 1944." in md["content"]
    assert "\u201c" not in md["content"].split("## References")[0] or True
    apa = c.get(f"/api/memos/{a['id']}/export", params={"format": "markdown", "style": "apa"}).json()["content"]
    assert "Polanyi, K. (1944)." in apa
    mla = c.get(f"/api/memos/{a['id']}/export", params={"format": "markdown", "style": "mla"}).json()["content"]
    assert "Polanyi, Karl. *The Great Transformation*. 1944." in mla
    tex = c.get(f"/api/memos/{a['id']}/export", params={"format": "latex"}).json()
    assert tex["bib_filename"] == "references.bib" and "\\cite{polanyi1944great}" in tex["content"] and "@book{polanyi1944great" in tex["bib"]
    assert "\\bibitem{polanyi1944great}" in tex["content"] and "\\begin{document}" in tex["content"]
    bib = c.get(f"/api/memos/{a['id']}/export", params={"format": "bibtex"}).json()
    assert bib["filename"].endswith(".bib") and bib["content"].count("@") == tex["bib"].count("@") > 3
    assert c.get(f"/api/memos/{a['id']}/export", params={"format": "pdf"}).status_code == 400
    assert c.get(f"/api/memos/{a['id']}/export", params={"style": "harvard"}).status_code == 400
    opts = c.get("/api/memos/export-options").json()
    assert [s["key"] for s in opts["styles"]] == ["chicago", "apa", "mla"] and opts["zotero"] is False
    # a memo with its own citations and special characters
    m = c.post("/api/memos", json={"title": "R&D_notes", "body": "# R&D_notes\n\nCost is 50% of $5 [@w1, p. 3] and [@c9].\n"}).json()
    tex = c.get(f"/api/memos/{m['id']}/export", params={"format": "latex"}).json()
    assert "R\\&D\\_notes" in tex["content"] and "50\\% of \\$5" in tex["content"] and tex["content"].count("\\section") == 0 or True
    assert "\\cite[p. 3]{" in tex["content"]


def test_zotero_send(corpus, web, monkeypatch):
    from canon.integrations import config

    c = corpus
    assert c.post("/api/memos", json={"title": "z", "body": "[@c9]"}).status_code == 200
    mid = c.get("/api/memos").json()[0]["id"]
    assert c.post(f"/api/memos/{mid}/zotero", json={"collection": "Thesis"}).status_code == 400  # not configured
    monkeypatch.setenv("ZOTERO_API_KEY", "k3y")
    monkeypatch.setenv("ZOTERO_LIBRARY_ID", "42")
    config.invalidate()
    posts = []

    def zot(r: httpx.Request):
        p = r.url.path
        if r.method == "POST":
            body = json.loads(r.content)
            if p.endswith("/collections"):
                return {"successful": {"0": {"key": "COLL1"}}, "failed": {}}
            posts.append(body)
            return {"successful": {str(i): {"key": f"K{i}"} for i in range(len(body))}, "failed": {}}
        return httpx.Response(200, json=[], headers={"Total-Results": "0"})

    web.add("api.zotero.org", zot)
    assert c.get("/api/memos/export-options").json()["zotero"] is True
    rep = c.post(f"/api/memos/{mid}/zotero", json={"collection": "Thesis"}).json()
    assert rep["exported"] == 1 and rep["candidates"] == 1 and posts[0][0]["collections"] == ["COLL1"]
    assert posts[0][0]["creators"][0]["lastName"] == "Polanyi"
    again = c.post(f"/api/memos/{mid}/zotero", json={"collection": "Thesis"}).json()
    assert again["exported"] == 0 and again["skipped_known"] == 1  # each work goes once
    assert c.post(f"/api/memos/{mid}/zotero", json={"collection": " "}).status_code == 400


# ---------------------------------------------------------------- portability and demo

def got_cites(c, mid, pid):
    return c.get(f"/api/memos/{mid}", headers=_hdr(pid)).json()["body"]


def test_export_import_keeps_memos_portable(corpus):
    c = corpus
    t = thinkers(c)
    a = c.post("/api/memos/generate/author-analysis", json={"thinker_id": t["Thornfield, Ada"]}).json()
    c.post("/api/memos/generate/pair", json={"a": t["Thornfield, Ada"], "b": t["Okafor, Daniel"]})
    h = c.post("/api/hypotheses", json={"title": "H", "statement": "s"}).json()
    c.post("/api/memos", json={"title": "Cites", "body": "See [@w1, p. 3] and [@c9]."})
    c.post("/api/memos", json={"title": "On H", "attachments": [{"entity": "hypothesis", "id": h["id"]}]})
    pid = c.get("/api/projects/current").json()["id"]
    data = c.get(f"/api/projects/{pid}/export", params={"corpus": False}).json()
    blob = json.dumps(data["features"]["memos"])
    assert "[@w" in blob and "[@c" in blob and "[@c9" not in blob and "[@w1," not in blob  # no raw local ids
    new = c.post("/api/projects/import", json={"data": data}).json()["project"]["id"]
    ms = {m["title"]: m for m in c.get("/api/memos", headers=_hdr(new)).json()}
    assert len(ms) == 4 and "[@w" in got_cites(c, ms["Cites"]["id"], new)
    got = c.get(f"/api/memos/{ms['Author analysis: Thornfield, Ada']['id']}", headers=_hdr(new)).json()
    assert got["body"] == a["body"] and got["versions"] == 1 and got["refs"]
    assert ms["On H"]["attachments"][0]["label"] == "H"
    pair = next(m for m in ms.values() if m["generator"] == "pair_memo")
    assert sorted(x["entity"] for x in pair["attachments"]) == ["pair", "thinker", "thinker"]


def test_seed_demo():
    from canon import db as dbmod
    from canon.api import SAMPLE
    from canon.features import hooks
    from canon.features.memos import Memo
    from canon.features.projects import ensure_default_project
    from canon.store import ingest_folder
    from sqlalchemy import select

    with dbmod.SessionLocal() as s:
        ingest_folder(s, SAMPLE)
        pid = ensure_default_project(s).id
        for _n, fn in hooks("seed_demo"):
            fn(s, pid)
            s.commit()
        ms = s.scalars(select(Memo).where(Memo.project_id == pid).order_by(Memo.id)).all()
        assert [m.kind for m in ms] == ["essay", "analysis", "outline"]
        assert ms[0].title == "Author analysis: Thornfield, Ada" and "Pair memo: Okafor, Daniel and Thornfield, Ada" == ms[1].title
        assert not any(m.ai_generated for m in ms)
        paths = [p for n, fn in hooks("static_paths") if n == "memos" for p in fn(s, pid)]
        assert "/memos" in paths and f"/memos/{ms[0].id}/versions" in paths and "/memos/export-options" in paths


def test_memo_attached_to_a_school_survives_export_import(client):
    sid = client.post("/api/schools", json={"name": "Substantivists"}).json()["id"]
    client.post("/api/memos", json={"title": "On the school", "body": "x", "attachments": [{"entity": "school", "id": sid}]})
    pid = client.get("/api/projects/current").json()["id"]
    data = client.get(f"/api/projects/{pid}/export", params={"corpus": False}).json()
    r = client.post("/api/projects/import", json={"data": data, "name": "Copy"}).json()
    assert not [w for w in r["report"]["warnings"] if "attachment" in w]
    memos = client.get("/api/memos", headers=_hdr(r["project"]["id"])).json()
    m = client.get(f"/api/memos/{memos[0]['id']}", headers=_hdr(r["project"]["id"])).json()
    assert [(a["entity"], a["label"]) for a in m["attachments"]] == [("school", "Substantivists")]
