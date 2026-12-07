"""Cohorts: the plan -> members -> check -> dossiers -> memo pipeline, with and without an AI provider."""
import json

import pytest

from canon import llm


def _setup(client):
    client.post("/api/ingest/sample")
    ts = {t["name"]: t["id"] for t in client.get("/api/thinkers").json()}
    return ts


class FakeClaude(llm.Provider):
    """Pretends to be Claude: answers by purpose-shaped JSON, charges tokens at real prices."""
    name = "anthropic"
    model = "claude-opus-5-5"
    bulk_model = "claude-haiku-5-5"

    def __init__(self):
        self.calls = []

    def available(self):
        return True

    def complete(self, system, prompt, bulk=True, max_tokens=4000):
        kind = ("members" if "Name its 6 to 12 members" in prompt else "memo" if "synthesis memo" in prompt
                else "plan" if "research plan" in prompt else "dossier")
        self.calls.append((kind, bulk))
        if kind == "members":
            text = json.dumps([{"name": "Tilly, C.", "circle": "founder", "why": "coined the thesis"},
                               {"name": "Skocpol, Theda", "circle": "member", "why": "state capacity"},
                               {"name": "Brewer, John", "circle": "founder", "why": "named the state type"}])
        elif kind == "memo":
            text = json.dumps({"headline": "Reyes borrows the tradition's periodisation", "memo": "## Memo\nAI memo text."})
        else:
            text = "An AI-written paragraph."
        # tokens exactly as the budget estimate assumes them, so spending tracks the estimate
        return llm.Completion(text, self.bulk_model if bulk else self.model, (len(system) + len(prompt)) // 4, max_tokens // 2)


@pytest.fixture()
def claude():
    p = FakeClaude()
    llm.set_provider(p)
    yield p
    llm.set_provider(None)


def test_rule_based_pipeline_end_to_end(client):
    ts = _setup(client)
    c = client.post("/api/cohorts", json={"phrase": "the fiscal-military state", "thinker_id": ts["Reyes, Tomas"], "cap_usd": 5}).json()
    assert c["status"] == "draft" and c["status_line"].startswith("0 members")
    cid = c["id"]
    r = client.post(f"/api/cohorts/{cid}/steps/plan").json()
    assert r["ai"]["method"] == "heuristic" and "Plan for testing" in r["cohort"]["plan"]
    assert r["cohort"]["status"] == "planned"

    r = client.post(f"/api/cohorts/{cid}/steps/members").json()
    assert r["added"] >= 3
    members = r["cohort"]["member_list"]
    assert all(m["origin"] in ("rule", "school") for m in members)
    # AI proposals applied through the queue (autopilot), so they are listed and undoable
    q = client.get("/api/queue", params={"kind": "cohorts."}).json()
    assert q["counts"].get("auto_applied") == len(members)

    # by hand: a never-cited name and a name matched by initial
    m1 = client.post(f"/api/cohorts/{cid}/members", json={"name": "Brewer, John", "circle": "founder"}).json()
    assert m1["origin"] == "human" and m1["person_id"] is None and not m1["engaged"]
    assert client.post(f"/api/cohorts/{cid}/members", json={"name": "Brewer, John"}).status_code == 400  # duplicate

    r = client.post(f"/api/cohorts/{cid}/steps/check").json()
    assert r["engaged"] >= 3 and r["never_cited"] >= 1
    r = client.post(f"/api/cohorts/{cid}/steps/dossiers").json()
    assert r["made"] == r["cohort"]["engaged"]
    done = [m for m in r["cohort"]["member_list"] if m["engaged"]]
    assert all("Passages" in m["dossier"] for m in done)
    assert next(m for m in r["cohort"]["member_list"] if m["name"].startswith("Brewer"))["dossier"] == ""

    r = client.post(f"/api/cohorts/{cid}/steps/memo").json()
    co = r["cohort"]
    assert co["status"] == "done" and co["thesis"] and "Member by member" in co["memo"]
    assert "members engaged" in co["status_line"] and "never cited" in co["status_line"] and "(cap $5.00)" in co["status_line"]
    assert co["steps"]["plan"]["method"] == "heuristic" and co["spent_usd"] == 0


def test_strike_again_and_stop(client):
    ts = _setup(client)
    cid = client.post("/api/cohorts", json={"phrase": "debt and the state", "thinker_id": ts["Reyes, Tomas"]}).json()["id"]
    assert client.post(f"/api/cohorts/{cid}/steps/all").json()["ran"] == ["plan", "members", "check", "dossiers", "memo"]
    co = client.get(f"/api/cohorts/{cid}").json()
    m = next(m for m in co["member_list"] if m["engaged"])
    r = client.patch(f"/api/cohorts/{cid}/members/{m['id']}", json={"decision": "strike"}).json()
    assert r["decision"] == "strike"
    assert client.get(f"/api/cohorts/{cid}").json()["engaged"] == co["engaged"] - 1
    assert client.patch(f"/api/cohorts/{cid}/members/{m['id']}", json={"decision": "maybe"}).status_code == 400
    # again rewrites that member's dossier
    a = client.post(f"/api/cohorts/{cid}/members/{m['id']}/again").json()
    assert a["member"]["dossier"] and a["ai"]["method"] == "heuristic"
    # never-cited members have nothing to write about
    nm = client.post(f"/api/cohorts/{cid}/members", json={"name": "Nobody, Nadia"}).json()
    assert client.post(f"/api/cohorts/{cid}/members/{nm['id']}/again").status_code == 400
    # stop and resume
    client.patch(f"/api/cohorts/{cid}", json={"stopped": True})
    assert client.post(f"/api/cohorts/{cid}/steps/plan").status_code == 400
    assert client.patch(f"/api/cohorts/{cid}", json={"stopped": False}).json()["status"] == "done"
    assert client.delete(f"/api/cohorts/{cid}/members/{nm['id']}").status_code == 200


def test_matching_notes_and_validation(client):
    ts = _setup(client)
    cid = client.post("/api/cohorts", json={"phrase": "market society", "thinker_id": ts["Reyes, Tomas"]}).json()["id"]
    m = client.post(f"/api/cohorts/{cid}/members", json={"name": "K. Polanyi"}).json()
    assert m["name"] == "Polanyi, Karl" and m["match_note"] == "matched by initial" and m["engaged"]
    m = client.post(f"/api/cohorts/{cid}/members", json={"name": "Weber"}).json()
    assert m["match_note"] == "matched by surname only" and m["name"] == "Weber, Max"
    assert client.post(f"/api/cohorts/{cid}/members", json={"name": "Reyes, Tomas"}).status_code == 400  # the target
    assert client.post("/api/cohorts", json={"phrase": " ", "thinker_id": ts["Reyes, Tomas"]}).status_code == 400
    assert client.post("/api/cohorts", json={"phrase": "x", "thinker_id": 9999}).status_code == 404
    assert client.post(f"/api/cohorts/{cid}/steps/check").status_code == 200
    assert client.post(f"/api/cohorts/{cid}/steps/nonsense").status_code == 404
    people = client.get(f"/api/cohorts/{cid}/people", params={"q": "till"}).json()
    assert people and people[0]["name"].startswith("Tilly")


def test_ai_path_budget_and_cost(client, claude):
    ts = _setup(client)
    cid = client.post("/api/cohorts", json={"phrase": "the fiscal-military state", "thinker_id": ts["Reyes, Tomas"], "cap_usd": 5}).json()["id"]
    co = client.get(f"/api/cohorts/{cid}").json()
    assert co["estimates"]["plan"] > 0 and co["estimate_text"].startswith("≈ $") and "(cap $5.00)" in co["estimate_text"]

    r = client.post(f"/api/cohorts/{cid}/steps/plan").json()
    assert r["ai"]["method"] == "llm" and r["cohort"]["plan"] == "An AI-written paragraph."
    assert r["cohort"]["plan_model"] == "anthropic:claude-opus-5-5"
    spent = r["cohort"]["spent_usd"]
    assert spent > 0 and r["cohort"]["steps"]["plan"]["cost_usd"] == pytest.approx(spent)

    r = client.post(f"/api/cohorts/{cid}/steps/members").json()
    names = {m["name"]: m for m in r["cohort"]["member_list"]}
    assert names["Tilly, Charles"]["match_note"] == "matched by initial" and names["Tilly, Charles"]["origin"] == "ai"
    assert names["Brewer, John"]["person_id"] is None
    client.post(f"/api/cohorts/{cid}/steps/check")
    r = client.post(f"/api/cohorts/{cid}/steps/dossiers").json()
    d = next(m for m in r["cohort"]["member_list"] if m["dossier"])
    assert d["dossier"] == "An AI-written paragraph." and d["dossier_model"] == "anthropic:claude-haiku-5-5" and d["dossier_cost"] > 0
    assert r["cohort"]["spent_usd"] > spent
    r = client.post(f"/api/cohorts/{cid}/steps/memo").json()
    assert r["cohort"]["thesis"].startswith("Reyes borrows") and r["ai"]["method"] == "llm"
    assert r["cohort"]["steps"]["memo"]["cost_usd"] > 0
    assert all(bulk == (kind == "dossier") for kind, bulk in claude.calls)  # dossiers use the cheap model, the rest judgment


def test_cap_refuses_a_step(client, claude):
    ts = _setup(client)
    cid = client.post("/api/cohorts", json={"phrase": "the fiscal-military state", "thinker_id": ts["Reyes, Tomas"], "cap_usd": 0.001}).json()["id"]
    r = client.post(f"/api/cohorts/{cid}/steps/plan")
    assert r.status_code == 400 and "cap $0.00" in r.json()["detail"] and "≈ $" in r.json()["detail"]
    assert client.get(f"/api/cohorts/{cid}").json()["plan"] == ""
    # run-all reports where it stopped instead of failing
    r = client.post(f"/api/cohorts/{cid}/steps/all").json()
    assert r["ran"] == [] and "cap" in r["blocked"]
    # raise the cap and it goes through; a cap hit part-way leaves the work done so far
    client.patch(f"/api/cohorts/{cid}", json={"cap_usd": 0.03})
    r = client.post(f"/api/cohorts/{cid}/steps/all").json()
    assert "plan" in r["ran"] and r["blocked"]
    co = r["cohort"]
    assert co["spent_usd"] <= co["cap_usd"]


def test_project_scoping_and_demo_seed(client):
    ts = _setup(client)
    cid = client.post("/api/cohorts", json={"phrase": "x", "thinker_id": ts["Reyes, Tomas"]}).json()["id"]
    other = client.post("/api/projects", json={"name": "Other"}).json()["id"]
    h = {"X-Canon-Project": str(other)}
    assert client.get("/api/cohorts", headers=h).json() == []
    assert client.get(f"/api/cohorts/{cid}", headers=h).status_code == 404
    assert client.post(f"/api/cohorts/{cid}/steps/plan", headers=h).status_code == 404
    # the thinker must belong to the project
    assert client.post("/api/cohorts", json={"phrase": "y", "thinker_id": ts["Reyes, Tomas"]}, headers=h).status_code == 404


def test_export_import_roundtrip(client):
    ts = _setup(client)
    cid = client.post("/api/cohorts", json={"phrase": "market society", "thinker_id": ts["Reyes, Tomas"]}).json()["id"]
    client.post(f"/api/cohorts/{cid}/steps/all")
    pid = client.get("/api/projects/current").json()["id"]
    data = client.get(f"/api/projects/{pid}/export").json()
    assert data["features"]["cohorts"]["cohorts"][0]["phrase"] == "market society"
    imp = client.post("/api/projects/import", json={"data": data, "name": "Copy"}).json()
    h = {"X-Canon-Project": str(imp["project"]["id"])}
    cs = client.get("/api/cohorts", headers=h).json()
    assert len(cs) == 1 and cs[0]["thesis"] and cs[0]["members"] > 0
    d = client.get(f"/api/cohorts/{cs[0]['id']}", headers=h).json()
    assert any(m["dossier"] for m in d["member_list"])


def test_seed_demo_hook(client):
    from canon import db as dbmod
    from canon.features.cohorts import seed_demo, static_paths
    from canon.features.projects import ensure_default_project

    _setup(client)
    with dbmod.SessionLocal() as s:
        pid = ensure_default_project(s).id
        seed_demo(s, pid)
        s.commit()
        paths = static_paths(s, pid)
    assert paths[0] == "/cohorts" and len(paths) == 2
    c = client.get("/api" + paths[1]).json()
    assert c["status"] == "done" and c["phrase"] == "the fiscal-military state"
    assert c["never_cited"] >= 1 and c["engaged"] >= 5
