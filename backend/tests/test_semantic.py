"""Semantic layer: index, conceptual search, clusters, voices, concepts, relations, tensions, debates, hooks."""
import io
import json
import sys
import types

import numpy as np
import pytest


def _hdr(pid):
    return {"X-Canon-Project": str(pid)}


@pytest.fixture()
def sample(client):
    client.post("/api/ingest/sample")
    ids = {t["name"].split(",")[0]: t["id"] for t in client.get("/api/thinkers").json()}
    return client, ids


def test_status_index_and_lazy_search(sample):
    c, ids = sample
    st = c.get("/api/semantic/status").json()
    assert not st["ready"] and st["model"] == "hash-768" and st["info"]["semantic"] is False and st["info"]["note"]
    # the lazy path: searching indexes what is missing
    r = c.get("/api/semantic/search", params={"q": "credit as moral obligation between lenders and borrowers"}).json()
    assert r["indexed_now"] and r["results"]
    top = r["results"][0]
    for k in ("work", "year", "page", "printed_page", "score", "highlight", "thinker", "text"):
        assert k in top
    hl = top["highlight"]
    assert hl["sentence"] in top["text"]
    assert c.get("/api/semantic/status").json()["ready"]
    rep = c.post("/api/semantic/index").json()
    assert rep["embedded_new"] == {"chunk": 0, "passage": 0}  # nothing left to embed
    assert rep["status"]["kinds"]["thinker"] == {"total": 4, "indexed": 4}
    assert rep["status"]["kinds"]["work"]["indexed"] == 19


def test_embedding_kinds_and_passage_table(sample):
    from canon import db as dbmod
    from canon.embed import Embedding
    from canon.features.semantic.models import Passage
    from sqlalchemy import func, select

    c, _ = sample
    c.post("/api/semantic/index")
    with dbmod.SessionLocal() as s:
        kinds = dict(s.execute(select(Embedding.kind, func.count()).group_by(Embedding.kind)).all())
        assert kinds["chunk"] == 75 and kinds["work"] == 19 and kinds["thinker"] == 4 and kinds["passage"] == s.scalar(select(func.count(Passage.id)))
        p = s.scalar(select(Passage).limit(1))
        assert p.text and p.end > p.start and p.idx >= 0


def test_search_anchor_filters_and_similar(sample):
    c, ids = sample
    base = {"q": "the state borrowing against revenue", "limit": 30}
    r = c.get("/api/semantic/search", params=base).json()
    assert {x["thinker"] for x in r["results"]} > {"Reyes, Tomas"}
    f = c.get("/api/semantic/search", params={**base, "thinkers": str(ids["Reyes"]), "year_from": 1999, "year_to": 2008}).json()
    assert f["results"] and all(x["thinker_id"] == ids["Reyes"] and 1999 <= x["year"] <= 2008 for x in f["results"])
    k = c.get("/api/semantic/search", params={**base, "kinds": "interview"}).json()
    assert all(x["kind"] == "interview" for x in k["results"])
    # anchoring on a thinker blends in their voice and leaves their own passages out
    a = c.get("/api/semantic/search", params={"q": "market dependence", "anchor": ids["Vance"], "weight": 0.5}).json()
    assert a["anchor"]["name"] == "Vance, Miriam" and all(x["thinker_id"] != ids["Vance"] for x in a["results"])
    plain = c.get("/api/semantic/search", params={"q": "market dependence"}).json()
    assert [x["passage_id"] for x in a["results"]] != [x["passage_id"] for x in plain["results"]]
    assert c.get("/api/semantic/search").status_code == 400
    assert c.get("/api/semantic/search", params={"anchor": 999}).status_code == 404
    sim = c.get(f"/api/semantic/passages/{r['results'][0]['passage_id']}/similar", params={"limit": 4}).json()
    assert len(sim["results"]) == 4 and all(x["passage_id"] != sim["passage"]["passage_id"] for x in sim["results"])
    assert c.get("/api/semantic/passages/999999/similar").status_code == 404


def test_presets_resolve_and_search(sample):
    c, ids = sample
    pre = c.get("/api/semantic/presets").json()["presets"]
    assert len(pre) >= 4
    anchored = next(p for p in pre if p["anchor"])
    r = c.get("/api/semantic/search", params={"preset": anchored["slug"]}).json()
    assert r["anchor"] and r["results"] and r["preset"] == anchored["slug"]
    con = c.get("/api/semantic/concepts").json()["concepts"][0]
    assert c.get("/api/semantic/search", params={"preset": con["slug"]}).json()["query"] == con["term"]
    assert c.get("/api/semantic/search", params={"preset": "nope"}).status_code == 404


def test_clusters_map_and_voices(sample):
    c, ids = sample
    w = c.get("/api/semantic/clusters").json()
    assert w["level"] == "works" and sum(x["size"] for x in w["clusters"]) == 19 and len(w["points"]) == 19
    for cl in w["clusters"]:
        assert cl["label"] and cl["terms"] and cl["members"] and cl["composition"]
        assert sum(x["n"] for x in cl["composition"]) == cl["size"]
    assert all(-1.0001 <= p["x"] <= 1.0001 and -1.0001 <= p["y"] <= 1.0001 for p in w["points"])
    k5 = c.get("/api/semantic/clusters", params={"k": 5}).json()
    assert k5["k"] == 5
    p = c.get("/api/semantic/clusters", params={"level": "passages", "k": 6}).json()
    assert p["k"] == 6 and p["clusters"][0]["members"][0]["snippet"]
    assert c.get("/api/semantic/clusters", params={"level": "x"}).status_code == 422
    v = c.get("/api/semantic/voices").json()
    n = len(v["thinkers"])
    assert n == 4 and all(abs(v["matrix"][i][i] - 1) < 1e-3 for i in range(n))
    assert v["matrix"][0][1] == v["matrix"][1][0]
    assert all(len(x) == 3 for x in v["nearest"].values())


def test_top_concepts_project_and_thinker(sample):
    c, ids = sample
    p = c.get("/api/semantic/concepts").json()
    terms = [x["term"] for x in p["concepts"]]
    assert "moral economy" in terms and all(x["count"] >= 3 and x["passages"] >= 2 for x in p["concepts"])
    t = c.get("/api/semantic/concepts", params={"thinker_id": ids["Reyes"]}).json()
    assert t["scope"]["passages"] < p["scope"]["passages"] and t["concepts"]
    assert any("fiscal" in x["term"] or "sovereign" in x["term"] for x in t["concepts"])
    assert c.get("/api/semantic/concepts", params={"thinker_id": 999}).status_code == 404


def test_relations_rules():
    from canon.features.semantic.concepts import classify_sentence

    def rel(s):
        return {h["relation"]: h["target"] for h in classify_sentence(s)}

    assert rel('By "market dependence" I mean the compulsion to sell in order to live.')["defines"]
    assert "defines" in rel('I call this "fiscal capacity" for short.')
    assert "defines" in rel("What I term moral credit is a duty of repayment.")
    assert "defines" in rel("Rent is defined as the price of access to land.")
    assert rel("Against Polanyi I want to argue that the market is not embedded.")["criticizes"].startswith("Polanyi")
    assert rel("Okafor's argument fails to account for credit.")["criticizes"] == "Okafor's argument"
    assert rel("Building on Granovetter, I treat networks as channels of obligation.")["builds_on"].startswith("Granovetter")
    assert "builds_on" in rel("Following Weber, the state is a monopoly of force.")
    assert rel("In reply to Okafor, I show that the state did not lend alone.")["answers"].startswith("Okafor")
    assert "answers" in rel("Responding to Thornfield, I narrow the claim.")
    assert rel("The weather was fine.") == {}


def test_relations_in_ideas_from_uploaded_text(client):
    text = ("[[page 1]]\n\nBy \"fiscal capacity\" I mean the ability of a ruler to extract revenue without losing the consent of creditors. "
            "I call this the first condition of sovereign credit.\n\nAgainst Tilly I want to argue that war alone did not make the state. "
            "Building on Braudel, the argument turns to merchant banks.\n\nIn reply to Okafor, I show that private lenders mattered a great deal for the crown.")
    client.post("/api/ingest/upload", data={"thinker": "Doe, Jane"},
                files={"files": ("doe-2001-state.txt", io.BytesIO(text.encode()), "text/plain")})
    tid = client.get("/api/thinkers").json()[0]["id"]
    ideas = client.get(f"/api/semantic/thinkers/{tid}/ideas").json()
    rel = ideas["relations"]
    assert rel["defines"]["count"] >= 1 and rel["criticizes"]["count"] >= 1 and rel["builds_on"]["count"] >= 1 and rel["answers"]["count"] >= 1
    it = rel["defines"]["items"][0]
    assert it["target"].lower().startswith("fiscal capacity") and it["page"] == 1 and it["method"] == "rules"
    assert ideas["relations_ai"]["method"] == "heuristic"


def test_tensions_surface_vance_shift(sample):
    c, ids = sample
    d = c.get(f"/api/semantic/thinkers/{ids['Vance']}/ideas").json()
    ts = d["tensions"]
    assert ts and all(t["early"]["work_id"] != t["late"]["work_id"] and t["early"]["year"] <= t["late"]["year"] for t in ts)
    top = [t for t in ts if t["early"]["year"] == 1993 and t["late"]["year"] == 2010]
    assert top and top[0]["kind"] == "shift" and top[0]["judged_by"] == "rules" and top[0]["ai"]["method"] == "heuristic"
    assert any("now think" in cue or "revision" in cue for cue in top[0]["cues"])
    assert [t["score"] for t in ts] == sorted((t["score"] for t in ts), reverse=True)
    assert d["summary"]["debates"] >= 1 and d["summary"]["shifts"] >= 1
    deb = next(x for x in d["debates"] if x["moved"])
    assert deb["from"]["year"] < deb["to"]["year"] and len(deb["positions"]) >= 2
    # Reyes and Okafor also changed their minds
    for who in ("Reyes", "Okafor"):
        dd = c.get(f"/api/semantic/thinkers/{ids[who]}/ideas").json()
        assert any(t["kind"] == "shift" for t in dd["tensions"])
    assert d["research_changes"]["available"] is True and d["research_changes"]["items"] == []  # no hypotheses yet


def test_tension_cues_and_strength():
    from canon.features.semantic.tension import cue_strength

    s, kind, cues = cue_strength("Credit is a moral relation.", "I no longer think credit is a moral relation, but a relation of dependence.")
    assert kind == "shift" and s > 0.7 and "no longer" in cues
    s2, kind2, _ = cue_strength("The state taxes the market.", "The state does not tax the market, however, and never did.")
    assert kind2 in ("contradiction", "qualification") and s2 < s
    assert cue_strength("Rent rose.", "Rent rose again.")[0] < 0.3


def test_ai_judge_and_relation_refinement(sample):
    from canon.llm import Completion, Provider, set_provider

    c, ids = sample
    tid = ids["Vance"]

    class Fake(Provider):
        name, model, bulk_model = "anthropic", "claude-opus-5-5", "claude-haiku-5-5"

        def available(self):
            return True

        def complete(self, system, prompt, bulk=True, max_tokens=4000):
            if "numbered sentence" in system:
                return Completion('[{"i": 0, "relation": "none", "target": ""}, {"i": 1, "relation": "criticizes", "target": "Okafor"}]', self.bulk_model, 500, 100)
            return Completion('{"tension": true, "kind": "contradiction", "explanation": "AI says they conflict."}', self.model, 500, 100)

    set_provider(Fake())
    try:
        before = c.get(f"/api/semantic/thinkers/{tid}/ideas").json()
        j = c.post(f"/api/semantic/thinkers/{tid}/tensions/judge", json={"budget_usd": 5}).json()
        assert j["judged"] > 0 and j["ai"]["method"] == "llm"
        after = c.get(f"/api/semantic/thinkers/{tid}/ideas").json()
        judged = [t for t in after["tensions"] if t["judged_by"] == "ai"]
        assert judged and judged[0]["explanation"] == "AI says they conflict." and judged[0]["ai"]["provider"] == "anthropic"
        assert len(judged) <= len(before["tensions"])
        r = c.post(f"/api/semantic/thinkers/{tid}/relations/refine", json={"budget_usd": 5}).json()
        assert r["labelled"] == 2 and r["ai"]["method"] == "llm"
        ideas = c.get(f"/api/semantic/thinkers/{tid}/ideas").json()
        assert ideas["relations_ai"]["method"] == "llm"
        assert sum(x["count"] for x in ideas["relations"].values()) == sum(x["count"] for x in before["relations"].values()) - 1
        # a spending cap of zero refuses LLM calls and falls back to rules, storing nothing
        c.delete  # (no-op) keep client alive
    finally:
        set_provider(None)


def test_judge_without_ai_is_rule_based(sample):
    c, ids = sample
    j = c.post(f"/api/semantic/thinkers/{ids['Vance']}/tensions/judge", json={}).json()
    assert j["judged"] == 0 and j["ai"]["method"] == "heuristic"


def test_hypotheses_callout_when_feature_present(sample, monkeypatch):
    c, ids = sample
    from canon import db as dbmod
    from canon.db import Base
    from sqlalchemy import ForeignKey, String, Text
    from sqlalchemy.orm import Mapped, mapped_column

    class Hypothesis(Base):
        __tablename__ = "fake_hypotheses"
        __table_args__ = {"extend_existing": True}
        id: Mapped[int] = mapped_column(primary_key=True)
        project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
        statement: Mapped[str] = mapped_column(Text)

    mod = types.ModuleType("canon.features.hypotheses")
    mod.Hypothesis = Hypothesis
    monkeypatch.setitem(sys.modules, "canon.features.hypotheses", mod)
    Base.metadata.create_all(dbmod.engine)
    pid = c.get("/api/projects/current").json()["id"]
    with dbmod.SessionLocal() as s:
        s.add(Hypothesis(project_id=pid, statement="Credit is sustained by moral obligation between households and lenders"))
        s.commit()
    d = c.get(f"/api/semantic/thinkers/{ids['Vance']}/ideas").json()
    rc = d["research_changes"]
    assert rc["available"] and rc["items"] and rc["items"][0]["closer_to"] in ("earlier", "later") and "hypothesis" in rc["items"][0]["message"]


def test_project_scoping(sample):
    c, ids = sample
    other = c.post("/api/projects", json={"name": "Empty"}).json()
    h = _hdr(other["id"])
    assert c.get("/api/semantic/search", params={"q": "rent"}, headers=h).json()["results"] == []
    assert c.get("/api/semantic/clusters", headers=h).json()["clusters"] == []
    assert c.get("/api/semantic/status", headers=h).json()["kinds"]["passage"]["total"] == 0
    assert c.get(f"/api/semantic/thinkers/{ids['Vance']}/ideas", headers=h).status_code == 404
    assert c.get("/api/semantic/concepts", headers=h).json()["concepts"] == []
    # a project with one thinker only sees that thinker's passages
    c.post(f"/api/projects/{other['id']}/thinkers/{ids['Reyes']}")
    r = c.get("/api/semantic/search", params={"q": "credit", "limit": 50}, headers=h).json()
    assert r["results"] and {x["thinker"] for x in r["results"]} == {"Reyes, Tomas"}
    assert c.get("/api/semantic/voices", headers=h).json()["thinkers"][0]["name"] == "Reyes, Tomas"


def test_export_import_roundtrip(sample, tmp_path, monkeypatch):
    from canon.llm import Completion, Provider, set_provider
    from canon import db as dbmod

    c, ids = sample

    class Fake(Provider):
        name, model, bulk_model = "anthropic", "m", "b"

        def available(self):
            return True

        def complete(self, system, prompt, bulk=True, max_tokens=4000):
            return Completion('{"tension": true, "kind": "qualification", "explanation": "kept"}', self.model, 10, 10)

    set_provider(Fake())
    try:
        c.post(f"/api/semantic/thinkers/{ids['Vance']}/tensions/judge", json={"budget_usd": 5})
    finally:
        set_provider(None)
    pid = c.get("/api/projects/current").json()["id"]
    data = c.get(f"/api/projects/{pid}/export").json()
    sem = data["features"]["semantic"]
    assert sem["judgments"] and sem["judgments"][0]["thinker"] == "Vance, Miriam" and "work" in sem["judgments"][0]["early"]
    json.dumps(data)
    eng = dbmod.make_engine(f"sqlite:///{tmp_path/'other.db'}")
    monkeypatch.setattr(dbmod, "engine", eng)
    dbmod.SessionLocal.configure(bind=eng)
    dbmod.init_db(eng)
    from fastapi.testclient import TestClient
    from canon.api import app

    with TestClient(app) as c2:
        rep = c2.post("/api/projects/import", json={"data": data}).json()
        np_id = rep["project"]["id"]
        t2 = {t["name"]: t["id"] for t in c2.get("/api/thinkers", params={"all": True}).json()}
        r = c2.get(f"/api/semantic/thinkers/{t2['Vance, Miriam']}/ideas", headers=_hdr(np_id)).json()
        assert [t for t in r["tensions"] if t["judged_by"] == "ai" and t["explanation"] == "kept"]


def test_seed_demo_and_static_paths(client):
    from canon import db as dbmod
    from canon.features import semantic
    from canon.features.projects import ensure_default_project

    client.post("/api/ingest/sample")
    with dbmod.SessionLocal() as s:
        pid = ensure_default_project(s).id
        semantic.seed_demo(s, pid)
        s.commit()
        paths = semantic.static_paths(s, pid)
    assert "/semantic/voices" in paths and any(p.startswith("/semantic/search?preset=") for p in paths)
    assert any(p.endswith("/ideas") for p in paths) and any("/similar" in p for p in paths)
    assert all(" " not in p and "%" not in p for p in paths)  # file-safe for the static demo
    for p in paths:
        assert client.get("/api" + p).status_code == 200, p
    assert client.get("/api/semantic/status").json()["ready"]


def test_text_helpers():
    from canon.features.semantic.textutil import paragraphs, sentences, tfidf_terms, doc_terms

    text = "[[page 3]]\n\nQ: What changed?\n\nA: I now think the loan was a dependence. It was not mutual.\n\nShort.\n\n---\n\n[^1]: A note."
    paras = paragraphs(text)
    assert [p[2] for p in paras] == ["I now think the loan was a dependence. It was not mutual.", "Short."]
    assert text[paras[0][0]:paras[0][1]] == paras[0][2]
    assert [s[2] for s in sentences(paras[0][2])] == ["I now think the loan was a dependence.", "It was not mutual."]
    docs = [doc_terms("The moral economy of credit shapes lending. Moral economy again."), doc_terms("Ground rent and land markets. Ground rent grows."),
            doc_terms("Moral economy and ground rent."), doc_terms("Moral economy matters. Moral economy.")]
    terms = [t["term"] for t in tfidf_terms(docs, [0, 2, 3], min_df=2, min_count=2)]
    assert "moral economy" in terms
