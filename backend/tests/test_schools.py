"""Schools of thought: tree rules, members, analysis, suggestions through the queue, export/import, demo seed."""
import json

import pytest


def _hdr(pid):
    return {"X-Canon-Project": str(pid)}


@pytest.fixture()
def sc(client):
    """The sample corpus plus a small tree: Historical sociology > Fiscal-military state theory; Substantivists apart."""
    client.post("/api/ingest/sample")
    people = {}

    def pid(sur):
        if sur not in people:
            r = client.get("/api/schools/people", params={"q": sur}).json()
            people[sur] = next(x["person_id"] for x in r if x["name"].startswith(sur))
        return people[sur]

    mk = lambda name, **kw: client.post("/api/schools", json={"name": name, **kw}).json()  # noqa: E731
    hist, fisc, subst = mk("Historical sociology"), mk("Fiscal-military state theory", parent_id=None), mk("Substantivists")
    client.post(f"/api/schools/{fisc['id']}/parents", json={"school_id": hist["id"]})
    for s, who in ((fisc, [("Tilly", "founder"), ("Skocpol", "member"), ("Okafor", "member")]),
                   (subst, [("Polanyi", "founder"), ("Granovetter", "member"), ("Zelizer", "member"), ("Vance", "associate")]),
                   (hist, [("Weber", "founder")])):
        for sur, circle in who:
            assert client.post(f"/api/schools/{s['id']}/members", json={"person_id": pid(sur), "circle": circle}).status_code == 200
    return {"hist": hist["id"], "fisc": fisc["id"], "subst": subst["id"], "pid": pid}


def test_tree_dag_cycles_and_cone(client, sc):
    from canon import db as dbmod
    from canon.features.projects import ensure_default_project
    from canon.features.schools import cone_person_ids, school_list

    # a second parent is fine (a DAG); a cycle is refused with a readable message
    assert client.post(f"/api/schools/{sc['fisc']}/parents", json={"school_id": sc['subst']}).status_code == 200
    r = client.post(f"/api/schools/{sc['hist']}/parents", json={"school_id": sc['fisc']})
    assert r.status_code == 400 and "cycle" in r.json()["detail"]
    assert client.post(f"/api/schools/{sc['hist']}/parents", json={"school_id": sc['hist']}).status_code == 400
    idx = client.get("/api/schools").json()
    assert idx["counts"] == {"schools": 3, "trees": 2, "standalone": 0, "edges": 2}
    with dbmod.SessionLocal() as db:
        pid = ensure_default_project(db).id
        rows = {r["name"]: r for r in school_list(db, pid)}
        assert sorted(rows["Fiscal-military state theory"]["parent_ids"]) == sorted([sc["hist"], sc["subst"]])
        assert rows["Historical sociology"]["member_count"] == 1
        direct = cone_person_ids(db, pid, sc["hist"], cone=False)
        cone = cone_person_ids(db, pid, sc["hist"])
        assert len(direct) == 1 and len(cone) == 1 + 3  # Weber + Tilly, Skocpol, Okafor
        # a person in two schools of the cone is counted once
        assert len(cone_person_ids(db, pid, sc["hist"])) == len(set(cone_person_ids(db, pid, sc["hist"])))
    assert client.delete(f"/api/schools/{sc['fisc']}/parents/{sc['subst']}").status_code == 200
    m = client.get(f"/api/schools/{sc['hist']}/members").json()["members"]
    assert {x["name"].split(",")[0] for x in m} == {"Weber", "Tilly", "Skocpol", "Okafor"}
    assert {x["name"].split(",")[0]: x["direct"] for x in m}["Tilly"] is False
    assert client.post("/api/schools", json={"name": "historical sociology"}).status_code == 409


def test_members_circles_history_and_search(client, sc):
    pid = sc["pid"]("Tawney")
    assert client.post(f"/api/schools/{sc['subst']}/members", json={"person_id": pid}).status_code == 200
    assert client.post(f"/api/schools/{sc['subst']}/members", json={"person_id": pid}).status_code == 409
    assert client.patch(f"/api/schools/{sc['subst']}/members/{pid}", json={"circle": "associate", "note": "moral economy"}).json()["circle"] == "associate"
    assert client.patch(f"/api/schools/{sc['subst']}/members/{pid}", json={"circle": "guru"}).status_code == 400
    # new person by name (not yet in the corpus)
    r = client.post(f"/api/schools/{sc['subst']}/members", json={"person_name": "Marcel Mauss"}).json()
    assert r["name"].startswith("Mauss")
    res = client.get("/api/schools/people", params={"q": "mauss", "school_id": sc["subst"]}).json()
    assert res[0]["member"] is True and res[0]["events"] == 0
    members = client.get(f"/api/schools/{sc['subst']}/members").json()["members"]
    mem = {m["name"].split(",")[0]: m for m in members}
    assert mem["Vance"]["held"] and mem["Vance"]["thinker_id"] and not mem["Polanyi"]["held"]
    assert mem["Polanyi"]["events"] > 0 and mem["Tawney"]["note"] == "moral economy" and mem["Tawney"]["added_by"] == "human"
    assert client.delete(f"/api/schools/{sc['subst']}/members/{pid}").status_code == 200
    g = client.get(f"/api/schools/{sc['subst']}/growth").json()
    kinds = [e["kind"] for e in g["events"]]
    assert kinds.count("member_added") >= 6 and "member_removed" in kinds and g["members_over_time"][-1]["members"] == len(g["current_members"])
    assert client.patch(f"/api/schools/{sc['subst']}", json={"name": "Substantivist economic sociology"}).json()["name"].startswith("Substantivist")
    assert "renamed" in [e["kind"] for e in client.get(f"/api/schools/{sc['subst']}/growth").json()["events"]]


def test_citation_analysis(client, sc):
    c = client.get(f"/api/schools/{sc['subst']}/citations").json()
    assert c["total_events"] > 0 and c["papers"] and c["authors"]
    top = c["papers"][0]
    assert top["members_cited"] >= 1 and top["events"] >= top["members_cited"]
    assert {m["name"] for m in top["members"]} <= {m["name"] for m in c["members"]}
    assert sum(r["events"] for r in c["by_year"]) == c["total_events"]
    a = c["authors"][0]
    assert 0 < a["share"] <= 1 and a["events"] >= a["texts_citing"]
    # the cone includes sub-schools: Historical sociology has only Weber, plus the Fiscal strand below it
    narrow = client.get(f"/api/schools/{sc['hist']}/citations", params={"cone": False}).json()
    wide = client.get(f"/api/schools/{sc['hist']}/citations", params={"cone": True}).json()
    assert len(wide["members"]) == 4 and len(narrow["members"]) == 1 and wide["total_events"] > narrow["total_events"]


def test_compare_schools_balance_and_cards(client, sc):
    r = client.get("/api/schools/compare", params={"ids": f"{sc['fisc']},{sc['subst']}"}).json()
    assert r["rows"], "the sample texts cite both fiscal and substantivist authors"
    bal = [x["balance"] for x in r["rows"]]
    assert bal == sorted(bal, reverse=True) and all(0 <= b <= 100 for b in bal)
    row = r["rows"][0]
    assert len(row["schools"]) == 2 and all(s["events"] > 0 for s in row["schools"])
    assert row["events"] == sum(s["events"] for s in row["schools"])
    ev = [s["events"] for s in row["schools"]]
    assert row["balance"] == round(100 * min(ev) / max(ev), 1)
    person = row["schools"][0]["people"][0]
    assert person["works"] and person["events"] == sum(w["events"] for w in person["works"])
    assert client.get("/api/schools/compare", params={"ids": str(sc["fisc"])}).status_code == 400
    # cross-entity: what Okafor (a held thinker in Fiscal) cites against the Substantivists' held thinker, Vance
    x = client.get(f"/api/schools/{sc['fisc']}/cross", params={"other": sc["subst"]}).json()
    assert "Okafor, Daniel" in x["thinkers"] and "Vance, Miriam" in x["other_thinkers"]
    assert all(s["events"] > 0 and s["other_events"] > 0 for s in x["shared"])
    solo = client.get(f"/api/schools/{sc['fisc']}/cross").json()
    assert solo["cited"] and "other" not in solo


def test_thinker_vs_all_schools(client, sc):
    tid = next(t["id"] for t in client.get("/api/thinkers").json() if t["name"].startswith("Okafor"))
    r = client.get(f"/api/schools/thinker/{tid}").json()
    by = {x["name"]: x for x in r["rows"]}
    assert by["Fiscal-military state theory"]["events"] > 0 and by["Fiscal-military state theory"]["members_cited"] >= 1
    assert 0 < by["Fiscal-military state theory"]["share"] <= 1 and r["total_events"] > 0
    assert client.get("/api/schools/thinker/9999").status_code == 404


def test_rule_based_member_suggestions_go_through_queue_with_undo(client, sc):
    r = client.post("/api/schools/suggest", json={"action": "members", "school_id": sc["fisc"], "use_ai": False}).json()
    assert r["ai"]["method"] == "heuristic" and r["queued"] == len(r["proposals"]) > 0 and r["applied"] == 0
    p = r["proposals"][0]
    assert p["kind"] == "schools.add_member" and p["status"] == "pending" and p["group"] == "Suggest members: Fiscal-military state theory"
    assert p["source"] == "heuristic" and "co-citing" in p["detail"].lower() or "Co-citing" in p["detail"]
    before = len(client.get(f"/api/schools/{sc['fisc']}/members").json()["members"])
    assert client.post(f"/api/queue/{p['id']}/approve").json()["status"] == "applied"
    m = client.get(f"/api/schools/{sc['fisc']}/members").json()["members"]
    assert len(m) == before + 1 and next(x for x in m if x["person_id"] == p["payload"]["person_id"])["added_by"] == "ai"
    assert client.post(f"/api/queue/{p['id']}/undo").json()["status"] == "undone"
    assert len(client.get(f"/api/schools/{sc['fisc']}/members").json()["members"]) == before
    # asking again does not duplicate suggestions already waiting
    again = client.post("/api/schools/suggest", json={"action": "members", "school_id": sc["fisc"], "use_ai": False}).json()
    assert again["skipped"] >= len(r["proposals"]) - 1
    st = client.get("/api/schools/status").json()
    assert st["autopilot"] is False and st["pending"] >= len(r["proposals"]) - 1
    prev = client.get(f"/api/schools/{sc['fisc']}/suggest-members").json()["candidates"]
    assert prev and all(c["why"] and 0 < c["score"] <= 1 for c in prev)


def test_autopilot_applies_and_undoes_proposals(client, sc):
    pr = client.get("/api/projects/current").json()
    client.patch(f"/api/projects/{pr['id']}", json={"autopilot": True})
    r = client.post("/api/schools/suggest", json={"action": "members", "school_id": sc["subst"], "use_ai": False}).json()
    assert r["applied"] == len(r["proposals"]) > 0 and all(p["status"] == "auto_applied" for p in r["proposals"])
    assert client.get("/api/schools/status").json()["auto_applied"] == r["applied"]
    n = len(client.get(f"/api/schools/{sc['subst']}/members").json()["members"])
    client.post(f"/api/queue/{r['proposals'][0]['id']}/undo")
    assert len(client.get(f"/api/schools/{sc['subst']}/members").json()["members"]) == n - 1


def test_discover_derive_grow_extend_rule_based(client, sc):
    d = client.post("/api/schools/suggest", json={"action": "discover", "phrase": "moral economy", "use_ai": False}).json()
    p = d["proposals"][0]
    assert p["kind"] == "schools.add_school" and p["group"] == "Discover school: moral economy" and p["payload"]["members"]
    client.post(f"/api/queue/{p['id']}/approve")
    new = next(s for s in client.get("/api/schools").json()["schools"] if s["name"] == "Moral economy")
    assert new["created_by"] == "ai" and new["member_count"] == len(p["payload"]["members"])
    client.post(f"/api/queue/{p['id']}/undo")
    assert all(s["name"] != "Moral economy" for s in client.get("/api/schools").json()["schools"])
    assert "Nothing" in client.post("/api/schools/suggest", json={"action": "discover", "phrase": "zzzqqq", "use_ai": False}).json()["message"]

    polanyi = sc["pid"]("Polanyi")
    dv = client.post("/api/schools/suggest", json={"action": "derive", "person_id": polanyi, "use_ai": False}).json()
    assert dv["proposals"][0]["payload"]["name"] == "Polanyi school" and dv["proposals"][0]["group"].startswith("Derive from")
    gr = client.post("/api/schools/suggest", json={"action": "grow", "person_ids": [sc["pid"]("Tilly"), sc["pid"]("Skocpol")], "use_ai": False}).json()
    assert gr["proposals"][0]["payload"]["name"].startswith("Circle of Tilly")
    tids = [t["id"] for t in client.get("/api/thinkers").json() if t["name"].startswith(("Okafor", "Reyes"))]
    gt = client.post("/api/schools/suggest", json={"action": "grow", "thinker_ids": tids, "use_ai": False}).json()
    assert gt["proposals"][0]["payload"]["name"].startswith("Circle of Okafor") or "Reyes" in gt["proposals"][0]["payload"]["name"]

    # extend: a school with enough members splits into co-citation strands; every proposal carries the parent
    for sur in ("Weingast", "North", "Hechter", "Mann", "Bendix"):
        client.post(f"/api/schools/{sc['hist']}/members", json={"person_id": sc["pid"](sur)})
    ex = client.post("/api/schools/suggest", json={"action": "extend", "school_id": sc["hist"], "use_ai": False}).json()
    subs = [p for p in ex["proposals"] if p["kind"] == "schools.add_school"]
    assert subs and all(p["payload"]["parent_ids"] == [sc["hist"]] and len(p["payload"]["members"]) >= 2 for p in subs)
    client.post(f"/api/queue/{subs[0]['id']}/approve")
    assert any(s["parent_ids"] == [sc["hist"]] and s["created_by"] == "ai" for s in client.get("/api/schools").json()["schools"] if s["name"] == subs[0]["payload"]["name"])
    assert client.post("/api/schools/suggest", json={"action": "bogus"}).status_code == 400


def test_ai_path_names_unknown_people_and_uses_judgment_model(client, sc, monkeypatch):
    from canon import ai
    from canon.llm import Completion, Provider

    seen = {}

    class Fake(Provider):
        name, model, bulk_model = "fake", "fake-judge", "fake-bulk"

        def available(self):
            return True

        def complete(self, system, prompt, bulk=True, max_tokens=4000):
            seen["bulk"], seen["prompt"] = bulk, prompt
            return Completion(json.dumps({"members": [
                {"name": "Hobsbawm, Eric", "circle": "associate", "why": "Marxist historian"},
                {"name": "Karl Mannheim", "circle": "member", "why": "sociology of knowledge"}]}), "fake-judge", 10, 10)

    monkeypatch.setattr(ai, "get_provider", lambda: Fake())
    monkeypatch.setattr(ai.demo, "is_demo", lambda: False)
    r = client.post("/api/schools/suggest", json={"action": "members", "school_id": sc["hist"]}).json()
    assert r["ai"]["method"] == "llm" and seen["bulk"] is False and "Historical sociology" in seen["prompt"]
    kinds = {p["payload"].get("person_name") or p["payload"]["person_id"] for p in r["proposals"]}
    assert "Karl Mannheim" in kinds and len(r["proposals"]) == 2 and all(p["source"] == "fake:fake-judge" for p in r["proposals"])
    new = next(p for p in r["proposals"] if p["payload"].get("person_name"))
    assert client.post(f"/api/queue/{new['id']}/approve").json()["status"] == "applied"
    assert any(m["name"].startswith("Mannheim") for m in client.get(f"/api/schools/{sc['hist']}/members").json()["members"])


def test_add_edge_proposal_refuses_cycle(client, sc):
    from canon import db as dbmod
    from canon.features.projects import ensure_default_project
    from canon.features.queue import propose

    with dbmod.SessionLocal() as db:
        project = ensure_default_project(db)
        p = propose(db, project, "schools.add_edge", "bad", {"parent_id": sc["fisc"], "child_id": sc["hist"]})
        db.commit()
        pid = p.id
    r = client.post(f"/api/queue/{pid}/approve")
    assert r.json()["status"] == "failed" and "cycle" in r.json()["error"]
    q = client.get("/api/queue").json()["items"]
    assert next(i for i in q if i["id"] == pid)["status"] == "failed"


def test_lists_and_project_scoping(client, sc):
    c = client.get(f"/api/schools/{sc['subst']}/citations").json()
    work_ids = [p["work_id"] for p in c["papers"][:3]]
    saved = client.post(f"/api/schools/{sc['subst']}/lists", json={"name": "To read", "kind": "papers", "items": work_ids}).json()
    assert len(saved["items"]) == len(work_ids)
    assert client.get(f"/api/schools/{sc['subst']}/lists").json()[0]["name"] == "To read"
    other = client.post("/api/projects", json={"name": "Elsewhere"}).json()
    assert client.get("/api/schools", headers=_hdr(other["id"])).json()["schools"] == []
    assert client.get(f"/api/schools/{sc['subst']}", headers=_hdr(other["id"])).status_code == 404
    assert client.get(f"/api/schools/{sc['subst']}/citations", headers=_hdr(other["id"])).status_code == 404
    assert client.delete(f"/api/schools/{sc['subst']}/lists/{saved['id']}").status_code == 200
    assert client.delete(f"/api/schools/{sc['subst']}").status_code == 200
    assert len(client.get("/api/schools").json()["schools"]) == 2


def test_export_import_roundtrip(client, sc):
    pr = client.get("/api/projects/current").json()
    client.post("/api/schools/suggest", json={"action": "members", "school_id": sc["fisc"], "use_ai": False})
    data = client.get(f"/api/projects/{pr['id']}/export").json()
    feat = data["features"]["schools"]
    assert len(feat["schools"]) == 3 and len(feat["edges"]) == 1 and feat["members"][0]["person"].count("|") == 1
    assert "person_id" not in json.dumps(feat) and "school_id" not in json.dumps(feat)
    dup = client.post(f"/api/projects/{pr['id']}/duplicate").json()["project"]
    new = client.get("/api/schools", headers=_hdr(dup["id"])).json()
    assert new["counts"] == {"schools": 3, "trees": 1, "standalone": 1, "edges": 1}
    old = {s["name"]: s["member_count"] for s in client.get("/api/schools").json()["schools"]}
    assert {s["name"]: s["member_count"] for s in new["schools"]} == old


def test_seed_demo_and_static_paths(client):
    from canon import db as dbmod
    from canon.features.projects import ensure_default_project
    from canon.features.schools import seed_demo, static_paths

    client.post("/api/ingest/sample")
    with dbmod.SessionLocal() as db:
        pid = ensure_default_project(db).id
        seed_demo(db, pid)
        db.commit()
        paths = static_paths(db, pid)
    idx = client.get("/api/schools").json()
    assert idx["counts"]["schools"] >= 5 and idx["counts"]["trees"] >= 1 and idx["counts"]["edges"] >= 3
    assert any(len(s["parent_ids"]) == 2 for s in idx["schools"]), "a school with two parents (a DAG)"
    q = client.get("/api/queue", params={"status": "pending"}).json()["items"]
    assert any(i["kind"].startswith("schools.") for i in q)
    assert len(paths) == len(set(paths))
    for p in paths:
        r = client.get("/api" + p)
        assert r.status_code == 200, p
    assert "/schools" in paths and any(p.startswith("/schools/thinker/") for p in paths)
