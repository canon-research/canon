"""Projects, the approval queue, the AI door and embeddings."""
import numpy as np


def _hdr(pid):
    return {"X-Canon-Project": str(pid)}


def test_projects_scope_thinkers_and_search(client):
    default = client.get("/api/projects/current").json()
    assert default["is_default"] and default["name"] == "My research"
    client.post("/api/ingest/sample")
    assert len(client.get("/api/thinkers").json()) == 4

    p = client.post("/api/projects", json={"name": "Fiscal sociology"}).json()
    assert p["thinkers"] == 0
    assert client.get("/api/thinkers", headers=_hdr(p["id"])).json() == []
    assert client.get("/api/search", params={"q": "rent"}, headers=_hdr(p["id"])).json()["total"] == 0
    avail = client.get(f"/api/projects/{p['id']}/available-thinkers").json()
    ada = next(t for t in avail if t["name"] == "Thornfield, Ada")
    client.post(f"/api/projects/{p['id']}/thinkers/{ada['id']}")
    assert [t["name"] for t in client.get("/api/thinkers", headers=_hdr(p["id"])).json()] == ["Thornfield, Ada"]
    assert client.get("/api/search", params={"q": "rent"}, headers=_hdr(p["id"])).json()["total"] > 0
    assert len(client.get("/api/thinkers", params={"all": True}, headers=_hdr(p["id"])).json()) == 4

    # rename, star, archive
    r = client.patch(f"/api/projects/{p['id']}", json={"name": "Fiscal sociology II", "starred": True}).json()
    assert r["name"] == "Fiscal sociology II" and r["starred"]
    assert client.get("/api/projects").json()[0]["id"] == p["id"]  # starred first
    client.patch(f"/api/projects/{p['id']}", json={"archived": True})
    assert p["id"] not in [x["id"] for x in client.get("/api/projects").json()]
    assert p["id"] in [x["id"] for x in client.get("/api/projects", params={"archived": True}).json()]
    assert client.patch(f"/api/projects/{default['id']}", json={"archived": True}).status_code == 400
    assert client.delete(f"/api/projects/{default['id']}").status_code == 400

    # uploads join the project they were made in
    import io
    files = {"files": ("note.txt", io.BytesIO(b"[[page 1]]\n\nAs Weber (1922, 4) argued, rule is legitimate."), "text/plain")}
    client.post("/api/ingest/upload", data={"thinker": "Doe, Jane"}, files=files, headers=_hdr(p["id"]))
    names = [t["name"] for t in client.get("/api/thinkers", headers=_hdr(p["id"])).json()]
    assert "Doe, Jane" in names
    assert "Doe, Jane" not in [t["name"] for t in client.get("/api/thinkers").json()]


def test_views_and_stars(client):
    v = client.post("/api/views", json={"name": "Polanyi only", "route": "#/thinker/1/universe", "state": {"top": 10}}).json()
    assert client.get("/api/views").json()[0]["state"] == {"top": 10}
    client.patch(f"/api/views/{v['id']}", json={"starred": True})
    client.put("/api/stars/person/7")
    assert client.get("/api/stars").json() == [{"entity": "person", "entity_id": 7}]
    client.delete("/api/stars/person/7")
    assert client.get("/api/stars").json() == []
    assert client.put("/api/stars/nonsense/1").status_code == 400
    other = client.post("/api/projects", json={"name": "Other"}).json()
    assert client.get("/api/views", headers=_hdr(other["id"])).json() == []
    assert client.delete(f"/api/views/{v['id']}", headers=_hdr(other["id"])).status_code == 404


def test_export_import_roundtrip_and_duplicate(client, tmp_path, monkeypatch):
    client.post("/api/ingest/sample")
    pid = client.get("/api/projects/current").json()["id"]
    tid = client.get("/api/thinkers").json()[0]["id"]
    client.post("/api/views", json={"name": "v", "route": "#/x"})
    client.put(f"/api/stars/thinker/{tid}")
    exp = client.get(f"/api/projects/{pid}/export").json()
    assert exp["format"] == "canon-project/1" and len(exp["corpus"]) == 4
    assert exp["corpus"][0]["works"][0]["pages"][0]["text"]

    dup = client.post(f"/api/projects/{pid}/duplicate").json()["project"]
    assert dup["name"].endswith("(copy)") and dup["thinkers"] == 4 and not dup["is_default"]
    assert len(client.get("/api/views", headers=_hdr(dup["id"])).json()) == 1

    # import into a fresh database: the corpus comes along and citations are re-extracted
    from canon import db as dbmod
    eng = dbmod.make_engine(f"sqlite:///{tmp_path/'other.db'}")
    monkeypatch.setattr(dbmod, "engine", eng)
    dbmod.SessionLocal.configure(bind=eng)
    dbmod.init_db(eng)
    r = client.post("/api/projects/import", json={"data": exp}).json()
    assert r["report"]["works_added"] == 19 and r["report"]["events"] > 300 and not r["report"]["missing_thinkers"]
    new = r["project"]
    assert len(client.get("/api/thinkers", headers=_hdr(new["id"])).json()) == 4
    assert client.get("/api/stars", headers=_hdr(new["id"])).json()[0]["entity"] == "thinker"
    assert client.post("/api/projects/import", json={"data": {"format": "nope"}}).status_code == 400


def test_queue_approve_reject_undo_and_autopilot(client):
    from canon import db as dbmod
    from canon.features.projects import Project
    from canon.features.queue import propose, register
    from canon.models import Setting

    def apply(db, project_id, payload):
        db.add(Setting(key=payload["k"], value="1"))
        return {"k": payload["k"]}

    def undo(db, project_id, payload, info):
        db.delete(db.get(Setting, info["k"]))

    register("test.set", apply, undo, label="Set a flag")
    with dbmod.SessionLocal() as s:
        proj = s.get(Project, client.get("/api/projects/current").json()["id"])
        a = propose(s, proj, "test.set", "set A", {"k": "A"}, source="heuristic", group="g")
        b = propose(s, proj, "test.set", "set B", {"k": "B"}, group="g")
        s.commit()
        aid, bid = a.id, b.id
    q = client.get("/api/queue").json()
    assert q["counts"] == {"pending": 2} and not q["autopilot"]
    assert client.post(f"/api/queue/{aid}/approve").json()["status"] == "applied"
    assert client.post(f"/api/queue/{bid}/reject").json()["status"] == "rejected"
    with dbmod.SessionLocal() as s:
        assert s.get(Setting, "A") and not s.get(Setting, "B")
    assert client.post(f"/api/queue/{aid}/undo").json()["status"] == "undone"
    with dbmod.SessionLocal() as s:
        assert not s.get(Setting, "A")

    client.patch(f"/api/projects/{client.get('/api/projects/current').json()['id']}", json={"autopilot": True})
    with dbmod.SessionLocal() as s:
        proj = s.get(Project, client.get("/api/projects/current").json()["id"])
        c = propose(s, proj, "test.set", "set C", {"k": "C"})
        s.commit()
        assert c.status == "auto_applied" and s.get(Setting, "C")


def test_ai_door_falls_back_without_provider(client):
    from canon import ai, db as dbmod
    from canon.llm import Completion, Provider, set_provider

    with dbmod.SessionLocal() as s:
        r = ai.run(s, "t", "sys", "prompt", as_json=True, fallback=lambda: {"x": 1})
        assert r.method == "heuristic" and r.data == {"x": 1}

    class Fake(Provider):
        name, model, bulk_model = "anthropic", "claude-opus-5-5", "claude-haiku-5-5"

        def available(self):
            return True

        def complete(self, system, prompt, bulk=True, max_tokens=4000):
            return Completion('```json\n{"ok": true}\n```', self.bulk_model, 1000, 200)

    set_provider(Fake())
    try:
        with dbmod.SessionLocal() as s:
            b = ai.Budget(cap_usd=1.0)
            r = ai.run(s, "t", "sys", "prompt", as_json=True, budget=b)
            assert r.method == "llm" and r.data == {"ok": True} and r.cost_usd > 0 and b.calls == 1
            import pytest
            with pytest.raises(ai.BudgetExceeded):
                ai.run(s, "t", "sys", "x" * 400, budget=ai.Budget(cap_usd=0.0))
        st = client.get("/api/ai/status").json()
        assert st["provider"] == "anthropic" and not st["free"] and st["embeddings"]["model"] == "hash-768"
    finally:
        set_provider(None)


def test_hash_embeddings_rank_related_text_first(client):
    from canon import db as dbmod, embed

    docs = {1: "The moral economy of credit among rural households and their lenders",
            2: "Fiscal capacity, taxation and the military revolution in early modern states",
            3: "Credit, debt and moral obligations in village economies"}
    with dbmod.SessionLocal() as s:
        vecs = embed.ensure(s, "text", list(docs.items()))
        s.commit()
        again = embed.ensure(s, "text", list(docs.items()))
        assert np.allclose(vecs[1], again[1])
    top = embed.rank(embed.query_vec("credit and moral obligation"), vecs, k=3)
    assert top[0][0] in (1, 3) and top[-1][0] == 2
    labels = embed.kmeans(np.vstack(list(vecs.values())), 2)
    assert labels[0] == labels[2] != labels[1]
