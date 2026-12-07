"""Engagement: schemas, rule-based and AI judgments, human overrides, scoping, export/import, demo seeding."""
import json
import re

import pytest

H = lambda pid: {"X-Canon-Project": str(pid)}  # noqa: E731


def tid(client, surname):
    return next(t["id"] for t in client.get("/api/thinkers").json() if t["name"].startswith(surname))


@pytest.fixture()
def loaded(client):
    client.post("/api/ingest/sample")
    return client


def run(client, t, **body):
    return client.post(f"/api/engagement/thinkers/{t}/run", json=body).json()


def test_rule_classifier_uses_counts_placement_and_cues():
    from canon.features.engagement import rules
    from canon.features.engagement.rules import Passage, classify, default_schema

    d = default_schema()

    def mk(i, work, loc="footnote", form="explicit", text="Smith's account is well known."):
        return Passage(i, work, 1990 + work, 3, None, loc, form, text, None, None, f"Text {work}")

    many = [mk(i, 1 + i % 4, text="Building on Smith, we argue against his view, which fails to explain rent.") for i in range(12)]
    r = classify("Doe", "Adam Smith", many, d["depths"], d["relations"], 5)
    assert r["depth"] in ("central", "substantive")
    labels = {x["label"] for x in r["relations"]}
    assert {"builds-on", "criticizes"} <= labels and "cites" not in labels
    assert r["coverage"] if False else r["located"] == 12 and r["total"] == 12
    assert "rules" in r["rationale"] and "Doe cites Adam Smith 12 times" in r["rationale"]
    one = classify("Doe", "Adam Smith", [mk(1, 1, loc="reference_list", form="explicit", text="Smith 1776.")], d["depths"], d["relations"])
    assert one["depth"] == "passing" and [x["label"] for x in one["relations"]] == ["cites"]
    assert classify("Doe", "X", [], d["depths"], d["relations"])["depth"] == "not_assessed"
    # wildcard cue: "as * showed"
    assert "builds-on" in rules.find_cues("as Polanyi showed, markets are embedded", d["relations"])


def test_run_overview_people_and_judgments(loaded):
    c = loaded
    t = tid(c, "Thornfield")
    assert c.get(f"/api/engagement/thinkers/{t}/overview").json()["works"]["assessed"] > 0  # assessed on ingest
    dry = run(c, t, dry_run=True)
    assert dry["dry_run"] and dry["persons"] > 10 and dry["estimate_usd"] == 0
    res = run(c, t)
    assert res["judged"] == dry["persons"] and res["ai"]["method"] == "heuristic" and res["cost_usd"] == 0
    ov = c.get(f"/api/engagement/thinkers/{t}/overview").json()
    assert ov["works"]["assessed"] == ov["works"]["total"] > 20
    assert sum(d["works"] for d in ov["distribution"]) == ov["works"]["total"]
    assert [d["key"] for d in ov["distribution"]] == ["central", "substantive", "supporting", "passing", "not_assessed"]
    assert ov["top_central"] and "Filters change" in ov["caveat"]
    people = c.get(f"/api/engagement/thinkers/{t}/people").json()
    assert people["assessed"] == ov["persons"]["total"]
    first = next(iter(people["people"].values()))
    assert {"depth", "rationale", "relations", "importance", "status", "method"} <= set(first)
    table = c.get(f"/api/engagement/thinkers/{t}/judgments").json()
    assert table["rows"][0]["importance"] >= table["rows"][-1]["importance"]
    assert all(r["status"] == "auto" and r["method"] == "rules" for r in table["rows"])
    only_c = c.get(f"/api/engagement/thinkers/{t}/judgments", params={"depth": "central"}).json()
    assert only_c["total"] and all(r["depth"] == "central" for r in only_c["rows"])
    assert c.get(f"/api/engagement/thinkers/{t}/judgments", params={"q": "polanyi"}).json()["total"] == 1


def test_person_detail_evidence_pages_and_cited_back(loaded):
    c = loaded
    t, okafor = tid(c, "Thornfield"), tid(c, "Okafor")
    run(c, t)
    rows = c.get(f"/api/engagement/thinkers/{t}/judgments").json()["rows"]
    top = rows[0]
    d = c.get(f"/api/engagement/thinkers/{t}/persons/{top['person_id']}").json()
    assert d["depth"] == top["depth"] and d["person_judgment"]["judgment"]["rationale"]
    j = d["person_judgment"]["judgment"]
    assert j["coverage"]["located"] == j["coverage"]["total"] == top["events"]
    p = d["person_judgment"]["passages"][0]
    assert p["snippet"] and p["page"] and "printed_page" in p and p["work_title"]
    w = d["works"][0]
    assert w["judgment"]["status"] == "auto" and w["passages"] and w["importance"] >= d["works"][-1]["importance"]
    # Okafor is a held thinker: he is cited by Thornfield? no, so Thornfield's texts do not cite him back
    back = c.get(f"/api/engagement/thinkers/{okafor}/persons/{_person_of(c, t)}/cited-back").json()
    assert back["held"] and back["cited_back"] is False and "none of their texts" in back["text"]
    nobody = c.get(f"/api/engagement/thinkers/{t}/persons/{top['person_id']}/cited-back").json()
    assert nobody["held"] is False and nobody["cited_back"] is None and "not a thinker" in nobody["text"]


def _person_of(client, thinker_id):
    """The person id of a held thinker."""
    from canon import db as dbmod
    from canon.models import Thinker
    with dbmod.SessionLocal() as s:
        return s.get(Thinker, thinker_id).person_id


def test_cited_back_true_when_reciprocal(loaded):
    from canon import db as dbmod
    from canon.models import CitationEvent, Thinker, Work
    from sqlalchemy import select
    c = loaded
    a, b = tid(c, "Okafor"), tid(c, "Thornfield")
    with dbmod.SessionLocal() as s:  # the sample thinkers do not cite each other back: add one citation by Thornfield
        w = s.scalar(select(Work).where(Work.thinker_id == b))
        s.add(CitationEvent(work_id=w.id, person_id=s.get(Thinker, a).person_id, page=1, location="in_text", form="explicit",
                            raw="Okafor (1991)", snippet="Okafor (1991) shows how fiscal capacity grew.", confidence=0.9))
        s.commit()
        pid = s.get(Thinker, b).person_id
    r = c.get(f"/api/engagement/thinkers/{a}/persons/{pid}/cited-back").json()
    assert r["cited_back"] is True and r["events"] == 1 and r["texts"] == 1 and r["examples"][0]["snippet"].startswith("Okafor")
    assert "Thornfield cites Okafor back" in r["text"]


def test_human_override_survives_reruns_and_has_history(loaded):
    c = loaded
    t = tid(c, "Thornfield")
    run(c, t)
    row = c.get(f"/api/engagement/thinkers/{t}/judgments").json()["rows"][3]
    body = {"person_id": row["person_id"], "depth": "passing", "relations": [{"label": "ally", "event_ids": []}], "rationale": "Only a nod."}
    j = c.put(f"/api/engagement/thinkers/{t}/judgment", json=body).json()
    assert j["status"] == "human" and j["method"] == "human" and j["depth"] == "passing"
    res = run(c, t)
    assert res["human_kept"] >= 1
    after = c.get(f"/api/engagement/thinkers/{t}/persons/{row['person_id']}").json()["person_judgment"]["judgment"]
    assert after["depth"] == "passing" and after["rationale"] == "Only a nod." and after["status"] == "human"
    hist = c.get(f"/api/engagement/judgments/{j['id']}/history").json()
    assert [h["action"] for h in hist][0] == "override" and hist[-1]["action"] == "created" and hist[0]["after"]["depth"] == "passing"
    assert hist[0]["before"]["status"] == "auto"
    pm = c.get(f"/api/engagement/thinkers/{t}/people").json()["people"][str(row["person_id"])]
    assert pm["depth"] == "passing" and pm["status"] == "human"
    # validation
    assert c.put(f"/api/engagement/thinkers/{t}/judgment", json={"person_id": row["person_id"], "depth": "huge"}).status_code == 400
    assert c.put(f"/api/engagement/thinkers/{t}/judgment", json={"person_id": row["person_id"], "relations": [{"label": "nope"}]}).status_code == 400
    # revert: back to a rule-based judgment
    back = c.delete(f"/api/engagement/judgments/{j['id']}").json()
    assert back["status"] == "auto" and back["method"] == "rules"
    # an override on a work that has no judgment yet creates a human one
    w = c.get(f"/api/engagement/thinkers/{t}/persons/{row['person_id']}").json()["works"]
    if w:
        o = c.put(f"/api/engagement/thinkers/{t}/judgment", json={"person_id": row["person_id"], "cited_work_id": w[0]["cited_work_id"], "depth": "central"}).json()
        assert o["cited_work_id"] == w[0]["cited_work_id"] and o["status"] == "human"


def test_custom_schema_and_active_choice(loaded):
    c = loaded
    t = tid(c, "Vance")
    s = c.get("/api/engagement/schemas").json()
    assert len(s["schemas"]) == 1 and s["schemas"][0]["is_default"] and s["active"] == s["schemas"][0]["id"]
    assert [d["label"] for d in s["schemas"][0]["depths"]] == ["Central", "Substantive", "Supporting", "Passing", "Not assessed"]
    assert {r["key"] for r in s["schemas"][0]["relations"]} == {"builds-on", "criticizes", "ally", "comparison", "evidence", "subject", "cites", "misreads"}
    run(c, t)
    body = {"name": "Three tiers", "depths": [{"label": "Core"}, {"label": "Context"}, {"label": "Mention"}],
            "relations": [{"label": "Rebuts", "cues": ["against", "fails to"]}, {"label": "Uses", "cues": ["building on", "evidence"]}, {"label": "Name-check"}]}
    made = c.post("/api/engagement/schemas", json=body).json()
    assert [d["key"] for d in made["depths"]] == ["core", "context", "mention", "not_assessed"]
    assert made["depths"][0]["weight"] > made["depths"][1]["weight"] > made["depths"][2]["weight"]
    assert c.post("/api/engagement/schemas", json={**body, "depths": [{"label": "Only"}]}).status_code == 400
    assert c.put(f"/api/engagement/schemas/{s['active']}", json=body).status_code == 400  # built in
    assert c.delete(f"/api/engagement/schemas/{s['active']}").status_code == 400
    c.post(f"/api/engagement/schemas/{made['id']}/activate")
    assert c.get("/api/engagement/schemas").json()["active"] == made["id"]
    assert c.get(f"/api/engagement/thinkers/{t}/overview").json()["works"]["assessed"] == 0  # judged under the default
    run(c, t)
    ov = c.get(f"/api/engagement/thinkers/{t}/overview").json()
    assert [d["key"] for d in ov["distribution"]] == ["core", "context", "mention", "not_assessed"]
    assert sum(d["works"] for d in ov["distribution"]) == ov["works"]["total"]
    tab = c.get(f"/api/engagement/thinkers/{t}/judgments").json()
    assert {r["depth"] for r in tab["rows"]} <= {"core", "context", "mention"}
    assert any(rel["name"] in ("Rebuts", "Uses", "Name-check") for r in tab["rows"] for rel in r["relations"])
    edited = c.put(f"/api/engagement/schemas/{made['id']}", json={**body, "name": "Three tiers v2"}).json()
    assert edited["name"] == "Three tiers v2"
    assert c.delete(f"/api/engagement/schemas/{made['id']}").status_code == 400  # active
    c.post(f"/api/engagement/schemas/{s['active']}/activate")
    assert c.delete(f"/api/engagement/schemas/{made['id']}").json() == {"deleted": made["id"]}
    assert c.get(f"/api/engagement/thinkers/{t}/overview").json()["works"]["assessed"] > 0


def test_projects_keep_judgments_apart(loaded):
    c = loaded
    t = tid(c, "Reyes")
    run(c, t)
    other = c.post("/api/projects", json={"name": "Other", "thinker_ids": [t]}).json()
    assert c.get(f"/api/engagement/thinkers/{t}/overview", headers=H(other["id"])).json()["works"]["assessed"] == 0
    run_other = c.post(f"/api/engagement/thinkers/{t}/run", json={}, headers=H(other["id"])).json()
    assert run_other["judged"] > 0
    row = c.get(f"/api/engagement/thinkers/{t}/judgments").json()["rows"][0]
    c.put(f"/api/engagement/thinkers/{t}/judgment", json={"person_id": row["person_id"], "depth": "passing"}, headers=H(other["id"]))
    mine = c.get(f"/api/engagement/thinkers/{t}/people").json()["people"][str(row["person_id"])]
    assert mine["status"] == "auto"
    lonely = c.post("/api/projects", json={"name": "Empty"}).json()
    assert c.get(f"/api/engagement/thinkers/{t}/overview", headers=H(lonely["id"])).status_code == 404
    assert c.get("/api/engagement/schemas", headers=H(lonely["id"])).json()["schemas"][0]["is_default"]
    # deleting a project removes its judgments (schemas cascade)
    assert c.delete(f"/api/projects/{other['id']}").status_code == 200


class FakeLLM:
    """A scripted provider: depth+relations for the bulk step, prose for the judgment step. Costs real-looking money."""
    name, model, bulk_model = "anthropic", "claude-opus-5-5", "claude-haiku-5-5"

    def __init__(self):
        self.calls = []

    def available(self):
        return True

    def complete(self, system, prompt, bulk=True, max_tokens=4000):
        from canon.llm import Completion
        self.calls.append(bulk)
        if "Explain this citation" in prompt:
            return Completion("It is a critical aside.", self.model, 400, 60)
        ids = [int(x) for x in re.findall(r"\[E(\d+)\]", prompt)]
        works = [int(x) for x in re.findall(r"- work (\d+):", prompt)]
        if bulk:
            out = {"depth": "central", "relations": [{"label": "criticizes", "event_ids": ids[:2] + [999999]}, {"label": "bogus", "event_ids": []}],
                   "works": [{"id": works[0], "depth": "substantive"}] if works else []}
            return Completion(json.dumps(out), self.bulk_model, 3000, 300)
        out = {"rationale": f"Argues with the author at length (see E{ids[0]}).", "summary": "Sustained critique",
               "works": [{"id": works[0], "rationale": "Main target.", "summary": "Target"}] if works else []}
        return Completion(json.dumps(out), self.model, 3000, 300)


@pytest.fixture()
def fake_llm():
    from canon.llm import set_provider
    p = FakeLLM()
    set_provider(p)
    yield p
    set_provider(None)


def test_llm_path_labels_ai_costs_and_validates(loaded, fake_llm):
    c = loaded
    t = tid(c, "Okafor")
    dry = run(c, t, use_llm=True, dry_run=True, top=3, cap_usd=1.0)
    assert dry["llm_persons"] == 3 and dry["rule_based"] == dry["persons"] - 3 and dry["estimate_usd"] > 0
    res = run(c, t, use_llm=True, top=3, cap_usd=5.0)
    assert res["by_llm"] == 3 and res["by_rules"] == res["judged"] - 3 and res["ai"]["method"] == "llm" and res["cost_usd"] > 0
    rows = c.get(f"/api/engagement/thinkers/{t}/judgments").json()["rows"]
    ai_rows = [r for r in rows if r["method"] == "llm"]
    assert len(ai_rows) == 3
    j = ai_rows[0]["judgment"]
    assert j["depth"] == "central" and j["model"] == "claude-opus-5-5" or j["model"] == "claude-haiku-5-5"
    assert j["rationale"].startswith("Argues with the author") and j["summary"] == "Sustained critique"
    assert [r["label"] for r in j["relations"]] == ["criticizes"]           # the invented label was dropped
    assert 999999 not in j["relations"][0]["event_ids"]                      # and so was the invented event id
    assert j["coverage"]["located"] <= j["coverage"]["total"] and j["cost_usd"] >= 0
    d = c.get(f"/api/engagement/thinkers/{t}/persons/{ai_rows[0]['person_id']}").json()
    assert any(w["judgment"]["method"] == "llm" for w in d["works"])
    from canon import db as dbmod
    from canon.models import AIRun
    with dbmod.SessionLocal() as s:
        assert {r.purpose for r in s.query(AIRun)} == {"engagement.classify", "engagement.rationale"}


def test_spending_cap_stops_ai_and_falls_back_to_rules(loaded, fake_llm):
    c = loaded
    t = tid(c, "Okafor")
    one_person = 3000 * 0.10 / 1e6 * 1 + 300 * 0.5 / 1e6 + 3000 * 4 / 1e6 + 300 * 20 / 1e6  # what the fake charges per person
    res = run(c, t, use_llm=True, top=6, cap_usd=one_person * 1.3)
    assert res["capped"] and 0 < res["by_llm"] < 6 and res["by_rules"] > 0 and "cap" in res["ai"]["note"]
    assert res["cost_usd"] <= one_person * 1.3 + 1e-9
    zero = run(c, t, use_llm=True, top=6, cap_usd=0.0)
    assert zero["by_llm"] == 0 and zero["capped"]


def test_explain_a_citation_rule_based_and_ai(loaded, fake_llm):
    c = loaded
    t = tid(c, "Okafor")
    ev = c.get(f"/api/thinkers/{t}/ledger/{c.get(f'/api/thinkers/{t}/universe').json()['persons'][0]['id']}").json()["citing_texts"][0]["events"][0]
    r = c.get(f"/api/engagement/events/{ev['id']}/explain").json()
    assert r["ai"]["method"] == "heuristic" and "Explained by rules" in r["paragraph"]
    assert not fake_llm.calls
    a = c.get(f"/api/engagement/events/{ev['id']}/explain", params={"use_ai": True}).json()
    assert a["ai"]["method"] == "llm" and a["ai"]["cost_usd"] > 0 and fake_llm.calls
    lonely = c.post("/api/projects", json={"name": "Empty"}).json()
    assert c.get(f"/api/engagement/events/{ev['id']}/explain", headers=H(lonely["id"])).status_code == 404


def test_timeline_small_multiples_respect_filters(loaded):
    c = loaded
    t = tid(c, "Thornfield")
    tl = c.get(f"/api/engagement/thinkers/{t}/timeline").json()
    assert tl["years"] and len(tl["persons"]) == 12 and tl["max_count"] >= 1
    assert sum(y["events"] for y in tl["years"]) + tl["undated"] == tl["totals"]["events"]
    p = tl["persons"][0]
    assert p["total"] == sum(n for _, n in p["by_year"]) + 0 or p["total"] >= sum(n for _, n in p["by_year"])
    assert p["peak_count"] == max(n for _, n in p["by_year"]) and p["first_year"] <= p["peak_year"] <= p["last_year"]
    assert tl["persons"][0]["total"] >= tl["persons"][-1]["total"]
    narrow = c.get(f"/api/engagement/thinkers/{t}/timeline", params={"year_from": 2000}).json()
    assert narrow["year_from"] >= 2000 and narrow["totals"]["events"] < tl["totals"]["events"]


def test_export_import_roundtrip(loaded):
    from canon import db as dbmod
    from canon.features import engagement
    from canon.features.projects import Project
    from canon.portable import ImportCtx
    c = loaded
    t = tid(c, "Thornfield")
    run(c, t)
    row = c.get(f"/api/engagement/thinkers/{t}/judgments").json()["rows"][0]
    c.put(f"/api/engagement/thinkers/{t}/judgment", json={"person_id": row["person_id"], "depth": "passing", "rationale": "mine"})
    pid = c.get("/api/projects/current").json()["id"]
    new = c.post("/api/projects", json={"name": "Copy", "thinker_ids": [t]}).json()
    with dbmod.SessionLocal() as s:
        data = engagement.export_project(s, pid)
        json.dumps(data)  # portable: plain JSON, no database ids
        assert data["judgments"] and all(isinstance(j["person"], str) for j in data["judgments"])
        assert any(j["status"] == "human" for j in data["judgments"])
        engagement.import_project(s, new["id"], data, ImportCtx(s))
        s.commit()
    got = c.get(f"/api/engagement/thinkers/{t}/judgments", headers=H(new["id"])).json()["rows"]
    mine = next(r for r in got if r["person_id"] == row["person_id"])
    assert mine["depth"] == "passing" and mine["status"] == "human" and mine["judgment"]["rationale"] == "mine"
    assert c.get(f"/api/engagement/thinkers/{t}/overview", headers=H(new["id"])).json()["works"]["assessed"] > 0
    # relations keep their evidence events
    other = next(r for r in got if r["status"] == "auto" and r["relations"])
    assert c.get(f"/api/engagement/thinkers/{t}/persons/{other['person_id']}", headers=H(new["id"])).json()["person_judgment"]["passages"]


def test_seed_demo_and_static_paths(loaded):
    from canon import db as dbmod
    from canon.features import engagement
    from canon.features.projects import Project
    c = loaded
    pid = c.get("/api/projects/current").json()["id"]
    with dbmod.SessionLocal() as s:
        engagement.seed_demo(s, pid)
        s.commit()
        paths = engagement.static_paths(s, pid)
    for t in c.get("/api/thinkers").json():
        assert c.get(f"/api/engagement/thinkers/{t['id']}/overview").json()["works"]["assessed"] > 0
    assert len(paths) > 400 and len(set(paths)) == len(paths)
    assert all(c.get("/api" + p).status_code == 200 for p in paths[:60] + paths[-30:])
    assert any(p.endswith("/timeline?min_events=1&top=60&rank=events&self=false") for p in paths)
