"""Hypotheses: revisions, evidence, claim tests (rule-based and AI), scoping, export/import, seed."""
import json

import pytest

from canon import llm
from canon.llm import Completion

CLAIM = "Ground rent drove enclosure and the making of the land market."


@pytest.fixture()
def corpus(client):
    client.post("/api/ingest/sample")
    return client


def _hdr(pid):
    return {"X-Canon-Project": str(pid)}


def mk(client, **kw):
    body = {"title": "Rent", "statement": CLAIM, **kw}
    r = client.post("/api/hypotheses", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_revision_history(client):
    h = mk(client, confidence=0.4, tags=["land", "land", " rent "])
    assert h["tags"] == ["land", "rent"] and len(h["revisions"]) == 1 and h["revisions"][0]["note"] == "First statement"
    # title/tags alone make no revision; statement, status or confidence do
    h = client.patch(f"/api/hypotheses/{h['id']}", json={"title": "Rent II", "tags": ["x"]}).json()
    assert len(h["revisions"]) == 1
    h = client.patch(f"/api/hypotheses/{h['id']}", json={"status": "supported", "confidence": 0.8, "note": "read Marx"}).json()
    assert [r["n"] for r in h["revisions"]] == [2, 1]
    assert h["revisions"][0]["note"] == "read Marx" and h["revisions"][0]["confidence"] == 0.8
    h = client.patch(f"/api/hypotheses/{h['id']}", json={"statement": "Narrower claim."}).json()
    assert len(h["revisions"]) == 3 and h["revisions"][0]["statement"] == "Narrower claim."
    assert client.patch(f"/api/hypotheses/{h['id']}", json={"status": "bogus"}).status_code == 400
    assert client.patch(f"/api/hypotheses/{h['id']}", json={"confidence": 1.5}).status_code == 400
    assert client.post("/api/hypotheses", json={"title": " "}).status_code == 400
    assert client.get("/api/hypotheses").json()[0]["evidence"]["total"] == 0


def test_evidence_links(corpus):
    c = corpus
    h = mk(c)
    work = c.get("/api/thinkers").json()[0]
    w = c.get(f"/api/thinkers/{work['id']}/works").json()[0]
    led = c.get(f"/api/thinkers/{work['id']}/universe").json()["persons"][0]
    ev = c.get(f"/api/thinkers/{work['id']}/ledger/{led['id']}").json()["citing_texts"][0]["events"][0]
    base = f"/api/hypotheses/{h['id']}/evidence"
    e1 = c.post(base, json={"target_type": "event", "target_id": ev["id"], "stance": "support"}).json()
    assert e1["open"]["workId"] and e1["label"].startswith("Cites ")
    e2 = c.post(base, json={"target_type": "page", "work_id": w["id"], "page": 1, "stance": "weaken", "note": "hm"}).json()
    assert e2["excerpt"] and e2["printed_page"] is not None or e2["page"] == 1
    e3 = c.post(base, json={"target_type": "passage", "work_id": w["id"], "page": 1, "quote": "rent is a hinge",
                            "stance": "contradict", "added_by": "ai"}).json()
    memo = c.post("/api/memos", json={"title": "Notes", "body": "x"}).json()
    c.post(base, json={"target_type": "memo", "target_id": memo["id"], "stance": "irrelevant"})
    d = c.get(f"/api/hypotheses/{h['id']}").json()
    assert d["evidence"] == {"support": 1, "weaken": 1, "contradict": 1, "irrelevant": 1, "total": 4}
    assert [l["stance"] for l in d["links"]] == ["support", "weaken", "contradict", "irrelevant"]
    assert d["links"][2]["added_by"] == "ai"
    c.patch(f"/api/evidence/{e2['id']}", json={"stance": "support"})
    assert c.get("/api/hypotheses").json()[0]["evidence"]["support"] == 2
    assert c.post(base, json={"target_type": "passage", "work_id": w["id"], "page": 1, "stance": "support"}).status_code == 400
    assert c.post(base, json={"target_type": "page", "work_id": w["id"], "page": 999, "stance": "support"}).status_code == 404
    assert c.post(base, json={"target_type": "event", "target_id": 99999, "stance": "support"}).status_code == 404
    assert c.post(base, json={"target_type": "page", "work_id": w["id"], "page": 1, "stance": "meh"}).status_code == 400
    c.delete(f"/api/evidence/{e1['id']}")
    assert c.get(f"/api/hypotheses/{h['id']}").json()["evidence"]["total"] == 3
    # deleting a memo removes links to it
    c.delete(f"/api/memos/{memo['id']}")
    assert c.get(f"/api/hypotheses/{h['id']}").json()["evidence"]["total"] == 2


def test_rule_based_claim_test(corpus):
    c = corpus
    h = mk(c)
    t = c.post(f"/api/hypotheses/{h['id']}/test", json={"limit": 8}).json()
    assert t["ai"]["classify"]["method"] == "heuristic" and t["ai"]["summary"]["method"] == "heuristic"
    assert len(t["results"]) == 8 and sum(t["counts"].values()) == 8
    r0 = t["results"][0]
    assert {"work_id", "page", "printed_page", "excerpt", "stance", "reason", "thinker", "via"} <= set(r0)
    assert t["counts"]["support"] >= 1 and "Counts-based" in t["summary"]
    assert any(r["stance"] == "irrelevant" for r in t["results"])
    # stored and revisitable
    assert c.get(f"/api/claim-tests/{t['id']}").json()["results"] == t["results"]
    assert c.get(f"/api/hypotheses/{h['id']}").json()["tests"][0]["id"] == t["id"]
    assert [x["id"] for x in c.get("/api/claim-tests", params={"hypothesis_id": h["id"]}).json()] == [t["id"]]
    # a free claim
    f = c.post("/api/claims/test", json={"claim": "Credit and fiscal capacity built the modern state."}).json()
    assert f["hypothesis_id"] is None and f["counts"]["support"] >= 1
    assert c.post("/api/claims/test", json={"claim": " "}).status_code == 400
    # restricting to a thinker
    tid = c.get("/api/thinkers").json()[0]["id"]
    only = c.post("/api/claims/test", json={"claim": CLAIM, "thinker_ids": [tid]}).json()
    assert {r["thinker_id"] for r in only["results"]} == {tid}


def test_negation_cues():
    from canon.features.hypotheses.testing import rule_judge

    claim = "Fiscal capacity built the modern state."
    assert rule_judge(claim, "Fiscal capacity built the modern state through taxation.")["stance"] == "support"
    assert rule_judge(claim, "Fiscal capacity did not build the modern state; war did.")["stance"] == "weaken"
    assert rule_judge(claim, "Historians rejected the claim that fiscal capacity built the modern state.")["stance"] == "contradict"
    assert rule_judge(claim, "Gardens in the south were planted with roses and lavender.")["stance"] == "irrelevant"


def test_propose_evidence_goes_through_the_queue(corpus):
    c = corpus
    h = mk(c)
    t = c.post(f"/api/hypotheses/{h['id']}/test", json={}).json()
    keep = [i for i, r in enumerate(t["results"]) if r["stance"] != "irrelevant"]
    made = c.post(f"/api/claim-tests/{t['id']}/propose", json={"hypothesis_id": h["id"]}).json()["proposals"]
    assert len(made) == len(keep)
    assert c.get(f"/api/hypotheses/{h['id']}").json()["evidence"]["total"] == 0  # nothing applied yet
    assert c.post(f"/api/queue/{made[0]}/approve").json()["status"] == "applied"
    d = c.get(f"/api/hypotheses/{h['id']}").json()
    assert d["evidence"]["total"] == 1 and d["links"][0]["added_by"] == "ai"
    c.post(f"/api/queue/{made[0]}/undo")
    assert c.get(f"/api/hypotheses/{h['id']}").json()["evidence"]["total"] == 0


class Fake(llm.Provider):
    name, model, bulk_model = "fake", "claude-haiku-5-5", "claude-haiku-5-5"

    def __init__(self):
        self.calls = []

    def available(self):
        return True

    def complete(self, system, prompt, bulk=True, max_tokens=4000):
        self.calls.append((bulk, prompt))
        if "Answer ONLY with a JSON list" in prompt:
            n = prompt.count("\n[") 
            return Completion(json.dumps([{"i": i, "stance": "weaken" if i % 2 else "support", "reason": f"model {i}"}
                                          for i in range(min(n, 3))]), self.model, 100, 50)
        return Completion("The claim is partly supported. [@c1]", self.model, 100, 50)


def test_ai_classification_with_gaps_filled_by_rules(corpus):
    fake = Fake()
    llm.set_provider(fake)
    try:
        h = mk(corpus)
        t = corpus.post(f"/api/hypotheses/{h['id']}/test", json={"limit": 6}).json()
    finally:
        llm.set_provider(None)
    assert t["ai"]["classify"]["method"] == "llm" and t["ai"]["summary"]["method"] == "llm"
    assert t["summary"].startswith("The claim is partly supported")
    methods = [r["method"] for r in t["results"]]
    assert methods.count("llm") == 3 and methods.count("rules") == len(methods) - 3
    assert t["results"][1]["reason"] == "model 1" and t["results"][1]["stance"] == "weaken"
    assert fake.calls[0][0] is True and fake.calls[1][0] is False  # bulk classify, judgment summary


def test_project_scoping(corpus):
    c = corpus
    h = mk(c)
    t = c.post(f"/api/hypotheses/{h['id']}/test", json={}).json()
    p2 = c.post("/api/projects", json={"name": "Other"}).json()["id"]
    assert c.get("/api/hypotheses", headers=_hdr(p2)).json() == []
    assert c.get(f"/api/hypotheses/{h['id']}", headers=_hdr(p2)).status_code == 404
    assert c.patch(f"/api/hypotheses/{h['id']}", json={"title": "x"}, headers=_hdr(p2)).status_code == 404
    assert c.get(f"/api/claim-tests/{t['id']}", headers=_hdr(p2)).status_code == 404
    assert c.post(f"/api/hypotheses/{h['id']}/evidence", headers=_hdr(p2),
                  json={"target_type": "page", "work_id": 1, "page": 1, "stance": "support"}).status_code == 404
    # a project with no thinkers finds no passages
    empty = c.post("/api/claims/test", json={"claim": CLAIM}, headers=_hdr(p2)).json()
    assert empty["results"] == [] and "No passages" in empty["summary"]
    # a thinker outside the project cannot be pointed at
    r = c.post("/api/claims/test", json={"claim": CLAIM, "thinker_ids": [1]}, headers=_hdr(p2)).json()
    assert r["results"] == []
    assert c.delete(f"/api/hypotheses/{h['id']}").json() == {"deleted": h["id"]}
    assert c.get(f"/api/claim-tests/{t['id']}").status_code == 404  # tests go with the hypothesis


def test_hypothesis_export(corpus):
    c = corpus
    h = mk(c)
    t = c.post(f"/api/hypotheses/{h['id']}/test", json={}).json()
    c.post(f"/api/claim-tests/{t['id']}/propose", json={"hypothesis_id": h["id"], "indices": [0, 1]})
    for pid in [p["id"] for p in c.get("/api/queue", params={"status": "pending"}).json()["items"]]:
        c.post(f"/api/queue/{pid}/approve")
    md = c.get(f"/api/hypotheses/{h['id']}/export", params={"format": "markdown", "style": "apa"}).json()
    assert md["filename"] == "rent.md" and "## Statement" in md["content"] and "## References (APA 7)" in md["content"]
    assert "Revision history" in md["content"] and "(suggested by AI)" in md["content"]
    assert md["references"] >= 1 and "[@" not in md["content"]
    tex = c.get(f"/api/hypotheses/{h['id']}/export", params={"format": "latex"}).json()
    assert "\\cite[p." in tex["content"] and tex["bib"].startswith("@") and "\\begin{thebibliography}" in tex["content"]
    assert c.get(f"/api/hypotheses/{h['id']}/export", params={"format": "bibtex"}).json()["content"].startswith("@")
    assert c.get(f"/api/hypotheses/{h['id']}/export", params={"format": "docx"}).status_code == 400


def test_project_export_import_roundtrip(corpus):
    c = corpus
    h = mk(c)
    t = c.post(f"/api/hypotheses/{h['id']}/test", json={}).json()
    c.patch(f"/api/hypotheses/{h['id']}", json={"status": "weakened", "note": "n"})
    c.post(f"/api/hypotheses/{h['id']}/evidence", json={"target_type": "passage", "work_id": t["results"][0]["work_id"],
                                                        "page": t["results"][0]["page"], "quote": "q", "stance": "support"})
    tid = c.get("/api/thinkers").json()[0]["id"]
    led = c.get(f"/api/thinkers/{tid}/universe").json()["persons"][0]
    ev = c.get(f"/api/thinkers/{tid}/ledger/{led['id']}").json()["citing_texts"][0]["events"][0]
    c.post(f"/api/hypotheses/{h['id']}/evidence", json={"target_type": "event", "target_id": ev["id"], "stance": "weaken"})
    memo = c.post("/api/memos", json={"title": "Linked", "body": "b"}).json()
    c.post(f"/api/hypotheses/{h['id']}/evidence", json={"target_type": "memo", "target_id": memo["id"], "stance": "support"})
    pid = c.get("/api/projects/current").json()["id"]
    data = c.get(f"/api/projects/{pid}/export", params={"corpus": False}).json()
    assert data["features"]["hypotheses"]["hypotheses"][0]["revisions"][-1]["status"] == "weakened"
    r = c.post("/api/projects/import", json={"data": data, "name": "Copy"}).json()
    new = r["project"]["id"]
    got = c.get("/api/hypotheses", headers=_hdr(new)).json()
    assert len(got) == 1 and got[0]["evidence"]["total"] == 3 and got[0]["status"] == "weakened"
    d = c.get(f"/api/hypotheses/{got[0]['id']}", headers=_hdr(new)).json()
    assert len(d["revisions"]) == 2 and d["tests"] and d["tests"][0]["passages"] == len(t["results"])
    assert {l["target_type"] for l in d["links"]} == {"passage", "event", "memo"}
    memos = c.get("/api/memos", headers=_hdr(new)).json()
    assert [m["title"] for m in memos] == ["Linked"]
    # duplicate is project-scoped: editing the copy leaves the original alone
    c.patch(f"/api/hypotheses/{got[0]['id']}", json={"title": "Changed"}, headers=_hdr(new))
    assert c.get("/api/hypotheses").json()[0]["title"] == "Rent"


def test_seed_demo(tmp_path):
    from canon import db as dbmod
    from canon.features import hooks
    from canon.features.hypotheses import ClaimTest, EvidenceLink, Hypothesis, HypothesisRevision
    from canon.features.projects import ensure_default_project
    from canon.store import ingest_folder
    from canon.api import SAMPLE
    from sqlalchemy import func, select

    with dbmod.SessionLocal() as s:
        ingest_folder(s, SAMPLE)
        pid = ensure_default_project(s).id
        for _n, fn in hooks("seed_demo"):
            fn(s, pid)
            s.commit()
        hs = s.scalars(select(Hypothesis).where(Hypothesis.project_id == pid)).all()
        assert len(hs) == 2
        for h in hs:
            assert s.scalar(select(func.count()).select_from(HypothesisRevision).where(HypothesisRevision.hypothesis_id == h.id)) == 2
            assert s.scalar(select(func.count()).select_from(EvidenceLink).where(EvidenceLink.hypothesis_id == h.id)) >= 2
            assert s.scalar(select(func.count()).select_from(ClaimTest).where(ClaimTest.hypothesis_id == h.id)) == 1
        paths = [p for n, fn in hooks("static_paths") if n == "hypotheses" for p in fn(s, pid)]
        assert "/hypotheses" in paths and f"/hypotheses/{hs[0].id}" in paths
