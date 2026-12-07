"""Secondary literature: triage runs, two-tier harvesting, collections, research question, watches."""
import json

import pytest
from sqlalchemy import select

from canon import db as dbmod
from canon.features.triage import jobs, watches
from canon.features.triage.models import ExternalPaper, HarvestJob, KnownWork, PaperCite, Watch
from canon.models import Person, Thinker


def _hdr(pid):
    return {"X-Canon-Project": str(pid)}


def _oa_work(wid, title, year, authors=("Someone Else",), cited=0, abstract=None, doi=None):
    d = {"id": f"https://openalex.org/{wid}", "title": title, "publication_year": year, "cited_by_count": cited,
         "authorships": [{"author": {"display_name": a}} for a in authors], "type": "article"}
    if doi:
        d["doi"] = f"https://doi.org/{doi}"
    if abstract:
        d["abstract_inverted_index"] = {w: [i] for i, w in enumerate(abstract.split())}
    return d


AUTHORS = {"Karl Polanyi": ("A1", "Polanyi, Karl"), "Max Weber": ("A2", "Weber, Max")}
WORKS = {"A1": [_oa_work("W1", "The Great Transformation", 1944, ("Karl Polanyi",), 100),
                _oa_work("W2", "Trade and Market in the Early Empires", 1957, ("Karl Polanyi",), 40)],
         "A2": [_oa_work("W3", "Wirtschaft und Gesellschaft", 1922, ("Max Weber",), 80)]}
CITING = {"W1": [_oa_work("P1", "Markets, Moral Orders and Rule", 2015, ("Ines Marro",), 5,
                          "how rulers shape credit and markets", "10.5555/p1"),
                 _oa_work("P2", "Fields of Exchange", 2011, ("Odd Author",), 2),
                 _oa_work("P4", "Reflections on My Own Argument", 1960, ("Karl Polanyi",), 1)],
          "W2": [_oa_work("P2", "Fields of Exchange", 2011, ("Odd Author",), 2)],
          "W3": [_oa_work("P1", "Markets, Moral Orders and Rule", 2015, ("Ines Marro",), 5,
                          "how rulers shape credit and markets", "10.5555/p1"),
                 _oa_work("P4", "Reflections on My Own Argument", 1960, ("Karl Polanyi",), 1)]}


def openalex(req):
    p = req.url.path
    q = req.url.params
    if p.endswith("/authors"):
        aid, name = AUTHORS.get(q.get("search"), (None, None))
        return {"results": [{"id": f"https://openalex.org/{aid}", "display_name": q["search"], "works_count": 9}] if aid else []}
    if p.endswith("/works"):
        f = q.get("filter", "")
        if f.startswith("author.id:"):
            return {"results": WORKS[f.split(":")[1]]}
        if f.startswith("cites:"):
            return {"results": CITING[f.split(":")[1].split(",")[0]], "_filter": f}
    return (404, {})


@pytest.fixture()
def corpus(client, web):
    web.add("api.openalex.org", openalex)
    client.post("/api/ingest/sample")
    opts = client.get("/api/triage/options").json()
    persons = {t["name"]: t for t in opts["thinkers"]}
    cited = {p["name"]: p["id"] for p in opts["persons"]}
    return client, persons, cited


def _ent(pid):
    return {"kind": "person", "id": pid}


def test_run_over_held_texts_and_evidence(corpus):
    c, th, cited = corpus
    ids = [th[n]["id"] for n in ("Thornfield, Ada", "Okafor, Daniel", "Reyes, Tomas", "Vance, Miriam")]
    r = c.post("/api/triage/runs", json={"entities": [_ent(i) for i in ids], "min_entities": 2}).json()
    assert r["papers"] and r["total"] == len(r["papers"]) and all(p["in_db"] for p in r["papers"])
    assert [e["label"] for e in r["entities"]][0] == "Thornfield, Ada" and r["entities"][0]["seed"]
    top = r["papers"][0]
    assert top["breadth"] >= 2 and len(top["w"]) == 4 and top["minw"] == min(top["w"])
    assert 0 <= top["balance"] <= 100
    assert sum(h["papers"] for h in r["histogram"]) == r["total"]
    # a thinker's own text never counts as citing themselves
    ev = c.get(f"/api/triage/runs/{r['id']}/papers/{top['ref']}").json()
    own = th[top["authors"][0]]["id"]
    assert [len(card["works"]) for card in ev["cards"]] == top["w"]
    idx = ids.index(own)
    assert top["w"][idx] == 0 and ev["cards"][idx]["works"] == []
    # strict: only papers citing every entity
    s = c.post("/api/triage/runs", json={"entities": [_ent(i) for i in ids], "mode": "strict"}).json()
    assert all(p["breadth"] == 4 for p in s["papers"])
    # filters
    assert c.get(f"/api/triage/runs/{r['id']}", params={"show": "external"}).json()["papers"] == []
    t = top["title"].split()[0]
    assert top["ref"] in [p["ref"] for p in c.get(f"/api/triage/runs/{r['id']}", params={"q": t}).json()["papers"]]
    assert c.post("/api/triage/runs", json={"entities": [_ent(ids[0]), _ent(ids[0])]}).status_code == 400
    assert c.post("/api/triage/runs", json={"entities": [{"kind": "person", "id": 99999}]}).status_code == 404
    assert c.post("/api/triage/runs", json={"entities": [{"kind": "school", "id": 1}]}).status_code in (400, 404)
    # recompute and list
    again = c.post(f"/api/triage/runs/{r['id']}/recompute").json()
    assert again["total"] == r["total"] and len(c.get("/api/triage/runs").json()) == 2
    assert c.delete(f"/api/triage/runs/{s['id']}").json() == {"deleted": s["id"]}


def test_balance_and_minw_semantics():
    from canon.features.triage.engine import balance
    assert balance([2, 2, 2]) == pytest.approx(1.0)
    assert balance([6, 0, 0]) == 0.0
    assert 0 < balance([5, 1, 1]) < 1


def test_harvest_known_tier_and_external_papers_in_a_run(corpus):
    c, th, cited = corpus
    pol, web_ = cited["Polanyi, Karl"], cited["Weber, Max"]
    tid = th["Thornfield, Ada"]["thinker_id"]
    # the thinker tab: coverage of a thinker with no harvest yet
    cov = c.get(f"/api/triage/coverage/thinker/{tid}").json()
    assert cov["coverage"]["known_works"] == 0 and cov["coverage"]["held_texts"] == 6
    # harvest two persons through the queue (jobs can be queued for any person in the install)
    with dbmod.SessionLocal() as s:
        for pid in (pol, web_):
            t = Thinker(name=f"Tmp {pid}", person_id=pid)
            s.add(t)
        s.commit()
        tids = {t.person_id: t.id for t in s.scalars(select(Thinker))}
    from canon.features.projects import add_thinkers
    with dbmod.SessionLocal() as s:
        add_thinkers(s, 1, list(tids.values()))
        s.commit()
    j1 = c.post(f"/api/triage/coverage/thinker/{tids[pol]}/harvest", json={"max_works": 5}).json()
    j2 = c.post(f"/api/triage/coverage/thinker/{tids[web_]}/harvest", json={}).json()
    assert j1["status"] == "queued" and j2["status"] == "queued"
    again = c.post(f"/api/triage/coverage/thinker/{tids[pol]}/harvest", json={}).json()
    assert again["id"] == j1["id"]  # no duplicate job
    jobs.run_all()
    js = {j["id"]: j for j in c.get("/api/triage/jobs").json()}
    assert js[j1["id"]]["status"] == "done" and js[j1["id"]]["progress"] == js[j1["id"]]["total"] == 2
    assert js[j1["id"]]["works_found"] == 2 and js[j2["id"]]["status"] == "done"
    cov = c.get(f"/api/triage/coverage/thinker/{tids[pol]}").json()
    assert cov["coverage"]["known_works"] == 2 and cov["coverage"]["works_harvested"] == 2
    assert cov["coverage"]["citations_harvested"] == 4 and cov["coverage"]["citations_expected"] == 140
    assert cov["coverage"]["openalex_id"] == "A1"
    assert c.get(f"/api/links/person/{pol}").json()[0]["value"] == "A1"
    with dbmod.SessionLocal() as s:
        assert s.scalar(select(ExternalPaper.id).where(ExternalPaper.openalex_id == "P1"))
        assert s.query(PaperCite).count() == 6  # P1 and P4 cite W1 and W3, P2 cites W1 and W2

    # triage over Polanyi x Weber: the external paper citing both comes first
    r = c.post("/api/triage/runs", json={"entities": [_ent(pol), _ent(web_)], "mode": "strict"}).json()
    ext = [p for p in r["papers"] if not p["in_db"]]
    assert [p["title"] for p in ext] == ["Markets, Moral Orders and Rule"]
    assert ext[0]["breadth"] == 2 and ext[0]["w"] == [1, 1]
    # P4 is written by Polanyi: his own paper does not count as citing him, so it cites Weber only
    loose = c.post("/api/triage/runs", json={"entities": [_ent(pol), _ent(web_)], "min_entities": 1}).json()
    by = {p["title"]: p for p in loose["papers"]}
    assert by["Fields of Exchange"]["w"] == [2, 0] and by["Markets, Moral Orders and Rule"]["w"] == [1, 1]
    assert by["Reflections on My Own Argument"]["w"] == [0, 1]
    assert loose["total"] >= 2
    ev = c.get(f"/api/triage/runs/{loose['id']}/papers/{by['Fields of Exchange']['ref']}").json()
    assert {w["title"] for w in ev["cards"][0]["works"]} == {"The Great Transformation", "Trade and Market in the Early Empires"}
    assert c.get(f"/api/triage/runs/{loose['id']}", params={"show": "external"}).json()["matching"] >= 2


def test_jobs_cancel_failures_and_refusals(corpus, monkeypatch):
    c, th, cited = corpus
    tid = th["Okafor, Daniel"]["thinker_id"]
    j = c.post(f"/api/triage/coverage/thinker/{tid}/harvest", json={}).json()
    assert c.post(f"/api/triage/jobs/{j['id']}/cancel").json()["status"] == "cancelled"
    assert c.post(f"/api/triage/jobs/{j['id']}/cancel").status_code == 400
    jobs.run_all()  # nothing queued: cancelled jobs stay cancelled
    assert c.get("/api/triage/jobs").json()[0]["status"] == "cancelled"
    # no OpenAlex author with that name: the job fails with a readable error
    j = c.post(f"/api/triage/coverage/thinker/{tid}/harvest", json={}).json()
    jobs.run_all()
    failed = c.get("/api/triage/jobs", params={"status": "failed"}).json()
    assert failed[0]["id"] == j["id"] and "no OpenAlex author" in failed[0]["error"]
    # offline: refused up front
    monkeypatch.setenv("CANON_OFFLINE", "1")
    from canon.integrations import config
    config.invalidate()
    r = c.post(f"/api/triage/coverage/thinker/{tid}/harvest", json={})
    assert r.status_code == 503 and "offline" in r.json()["detail"].lower()
    assert c.post("/api/triage/watches/1/check").status_code in (404, 503)


def test_collections_and_scoping(corpus):
    c, th, cited = corpus
    ids = [th[n]["id"] for n in th]
    r = c.post("/api/triage/runs", json={"entities": [_ent(i) for i in ids]}).json()
    refs = [p["ref"] for p in r["papers"][:3]]
    col = c.post("/api/triage/collections", json={"name": "Reading", "refs": refs}).json()
    assert col["papers"] == 3 and [i["ref"] for i in col["items"]] == refs and all(i["in_db"] for i in col["items"])
    assert c.post(f"/api/triage/collections/{col['id']}/papers", json={"refs": refs[:1] + ["h99999"]}).json()["added"] == 0
    assert c.post(f"/api/triage/collections/{col['id']}/papers", json={"refs": ["bogus"]}).status_code == 400
    after = c.delete(f"/api/triage/collections/{col['id']}/papers/{refs[0]}").json()
    assert after["papers"] == 2
    assert c.patch(f"/api/triage/collections/{col['id']}", json={"name": "Core"}).json()["name"] == "Core"
    # a collection is an entity: papers citing the works whose titles match its members
    t = c.post("/api/triage/runs", json={"entities": [_ent(ids[0]), {"kind": "topic", "id": col["id"]}], "min_entities": 1}).json()
    assert t["entities"][1]["kind"] == "topic"
    # project scoping
    other = c.post("/api/projects", json={"name": "Other"}).json()["id"]
    assert c.get("/api/triage/collections", headers=_hdr(other)).json() == []
    assert c.get("/api/triage/runs", headers=_hdr(other)).json() == []
    assert c.get(f"/api/triage/collections/{col['id']}", headers=_hdr(other)).status_code == 404
    assert c.get(f"/api/triage/runs/{r['id']}", headers=_hdr(other)).status_code == 404
    assert c.post("/api/triage/runs", json={"entities": [{"kind": "topic", "id": col["id"]}]}, headers=_hdr(other)).status_code == 404
    assert c.delete(f"/api/triage/collections/{col['id']}").json() == {"deleted": col["id"]}


def test_research_question_rule_based_and_parking(corpus):
    c, th, cited = corpus
    ids = [th[n]["id"] for n in th]
    r = c.post("/api/triage/runs", json={"entities": [_ent(i) for i in ids]}).json()
    q = "how states use credit and fiscal capacity"
    out = c.post(f"/api/triage/runs/{r['id']}/relevance", json={"question": q, "threshold": 0.05, "park_name": "Parked"}).json()
    assert out["ai"]["method"] == "heuristic" and out["relevance"]["question"] == q
    scored = [p for p in out["papers"] if "relevance" in p]
    assert len(scored) == len(out["papers"]) and max(p["relevance"] for p in scored) > 0
    assert out["relevance"]["relevant"] > 0
    # parking goes through the review queue (Autopilot is off): nothing is in the collection until approved
    assert out["parked"]["status"] == "pending"
    col = c.get(f"/api/triage/collections/{out['parked']['collection_id']}").json()
    assert col["papers"] == 0
    c.post(f"/api/queue/{out['parked']['proposal_id']}/approve")
    assert c.get(f"/api/triage/collections/{col['id']}").json()["papers"] == out["relevance"]["relevant"]
    c.post(f"/api/queue/{out['parked']['proposal_id']}/undo")
    assert c.get(f"/api/triage/collections/{col['id']}").json()["papers"] == 0
    assert c.post(f"/api/triage/runs/{r['id']}/relevance", json={"question": " "}).status_code == 400
    # the question and scores persist on the run
    again = c.get(f"/api/triage/runs/{r['id']}").json()
    assert again["relevance"]["question"] == q and "relevance" in again["papers"][0]


def test_ai_judging_with_budget(corpus, monkeypatch):
    from canon import ai
    from canon.llm import Completion, Provider

    class Fake(Provider):
        name, model, bulk_model = "anthropic", "claude-haiku-5-5", "claude-haiku-5-5"
        calls = 0

        def available(self):
            return True

        def complete(self, system, prompt, bulk=True, max_tokens=4000):
            Fake.calls += 1
            papers = json.loads(prompt.split("Papers:\n")[1])
            out = [{"id": p["id"], "relevant": i % 2 == 0, "score": 0.9 if i % 2 == 0 else 0.1, "reason": "test"}
                   for i, p in enumerate(papers)]
            return Completion(json.dumps(out), "claude-haiku-5-5", 1000, 200)

    monkeypatch.setattr(ai, "get_provider", lambda: Fake())
    c, th, cited = corpus
    r = c.post("/api/triage/runs", json={"entities": [_ent(i["id"]) for i in th.values()]}).json()
    out = c.post(f"/api/triage/runs/{r['id']}/relevance", json={"question": "credit", "judge": True, "judge_top": 4}).json()
    assert out["ai"]["method"] == "llm" and out["ai"]["cost_usd"] > 0 and Fake.calls == 1
    judged = [p for p in out["papers"] if "judgment" in p]
    assert len(judged) == 4 and {p["judgment"]["relevant"] for p in judged} == {True, False}
    assert out["relevance"]["judged"] == 4
    # a zero budget: the rule-based judgment takes over and says so
    out = c.post(f"/api/triage/runs/{r['id']}/relevance", json={"question": "credit", "judge": True, "budget_usd": 0}).json()
    assert out["ai"]["method"] == "heuristic" and Fake.calls == 1 and "cap" in out["ai"]["note"]


def test_one_click_harvest_into_corpus(corpus, monkeypatch):
    c, th, cited = corpus
    with dbmod.SessionLocal() as s:
        p = ExternalPaper(openalex_id="P9", title="Open Paper on Credit", doi="10.5555/open", year=2014, authors='["Roe, Jane"]')
        s.add(p)
        s.commit()
        pid = p.id
    import canon.harvest as h
    seen = {}

    def fake(db, thinker, url=None, doi=None, title=None, year=None, kind=None):
        seen.update(thinker=thinker, doi=doi, title=title)
        t = h.get_thinker(db, thinker)
        db.commit()
        return {"work_id": None, "thinker_id": t.id, "url": "x", "events": 0}

    monkeypatch.setattr(h, "harvest_into", fake)
    r = c.post(f"/api/triage/papers/x{pid}/harvest", json={"thinker": "Roe, Jane"})
    assert r.status_code == 200 and seen == {"thinker": "Roe, Jane", "doi": "10.5555/open", "title": "Open Paper on Credit"}
    assert "Roe, Jane" in [t["name"] for t in c.get("/api/thinkers").json()]  # joined this project
    assert c.post("/api/triage/papers/h1/harvest", json={"thinker": "Roe, Jane"}).status_code == 400
    assert c.post("/api/triage/papers/x99999/harvest", json={"thinker": "Roe, Jane"}).status_code == 404


def test_watches_check_schedule_and_seen(corpus, web):
    c, th, cited = corpus
    pol = cited["Polanyi, Karl"]
    with dbmod.SessionLocal() as s:
        t = Thinker(name="Polanyi, Karl", person_id=pol)
        s.add(t)
        s.commit()
        tid = t.id
    from canon.features.projects import add_thinkers
    with dbmod.SessionLocal() as s:
        add_thinkers(s, 1, [tid])
        s.commit()
    w = c.post("/api/triage/watches", json={"kind": "thinker", "id": tid, "schedule": "weekly"}).json()
    assert w["schedule"] == "weekly" and w["new_count"] == 0 and w["last_checked"] is None and not w["due"]
    assert c.post("/api/triage/watches", json={"kind": "thinker", "id": tid, "schedule": "monthly"}).json()["id"] == w["id"]
    assert c.post("/api/triage/watches", json={"kind": "thinker", "id": tid, "schedule": "daily"}).status_code == 400
    # nothing harvested yet: the check says so instead of guessing
    assert "harvest" in c.post(f"/api/triage/watches/{w['id']}/check").json()["note"].lower()
    c.post(f"/api/triage/coverage/thinker/{tid}/harvest", json={})
    jobs.run_all()
    sent = []

    def handler(req):
        sent.append(dict(req.url.params))
        if "from_publication_date" in req.url.params.get("filter", ""):
            return {"results": [_oa_work("P3", "A Brand New Paper", 2026, ("New Author",), 0)]}
        return openalex(req)

    web.add("api.openalex.org", handler)
    res = c.post(f"/api/triage/watches/{w['id']}/check").json()
    assert res["new"] == 1 and res["watch"]["new_count"] == 1 and res["watch"]["last_checked"] and not res["watch"]["due"]
    assert any("from_publication_date" in p.get("filter", "") for p in sent)
    again = c.post(f"/api/triage/watches/{w['id']}/check").json()
    assert again["new"] == 0 and again["watch"]["new_count"] == 1  # already counted
    papers = c.get(f"/api/triage/watches/{w['id']}/papers").json()
    assert [p["title"] for p in papers] == ["A Brand New Paper"]
    assert c.post(f"/api/triage/watches/{w['id']}/seen").json()["new_count"] == 0
    assert c.patch(f"/api/triage/watches/{w['id']}", json={"schedule": "quarterly"}).json()["schedule"] == "quarterly"
    assert len(c.get("/api/triage/watches").json()) == 1
    assert c.delete(f"/api/triage/watches/{w['id']}").json() == {"deleted": w["id"]}


def test_scheduler_selects_due_watches_and_never_starts_in_tests(corpus):
    from datetime import timedelta

    from canon.features.triage.models import now
    c, th, cited = corpus
    assert watches.start_scheduler() is False and jobs.under_test()
    with dbmod.SessionLocal() as s:
        w = Watch(project_id=1, person_id=cited["Polanyi, Karl"], schedule="weekly", created_at=now() - timedelta(days=2))
        s.add(w)
        s.flush()
        assert not watches.due(w)
        w.last_checked = now() - timedelta(days=8)
        assert watches.due(w)
        w.schedule = "quarterly"
        assert not watches.due(w)


def test_export_import_roundtrip(corpus):
    c, th, cited = corpus
    ids = [th[n]["id"] for n in th]
    r = c.post("/api/triage/runs", json={"entities": [_ent(i) for i in ids], "name": "All four"}).json()
    with dbmod.SessionLocal() as s:
        x = ExternalPaper(openalex_id="PX", title="Outside Paper", year=2001, authors='["Roe, Jane"]')
        s.add(x)
        s.commit()
        xref = f"x{x.id}"
    c.post("/api/triage/collections", json={"name": "Keep", "refs": [r["papers"][0]["ref"], xref]})
    c.post("/api/triage/watches", json={"kind": "person", "id": cited["Polanyi, Karl"], "schedule": "weekly"})
    data = c.get("/api/projects/1/export").json()
    f = data["features"]["triage"]
    assert f["runs"][0]["name"] == "All four" and f["collections"][0]["papers"][0]["held"] and f["watches"][0]["person"] == "polanyi|karl"
    imp = c.post("/api/projects/import", json={"data": data, "name": "Copy"}).json()
    pid = imp["project"]["id"]
    assert [x["name"] for x in c.get("/api/triage/runs", headers=_hdr(pid)).json()] == ["All four"]
    run2 = c.get("/api/triage/runs", headers=_hdr(pid)).json()[0]
    assert run2["paper_count"] == r["total"]
    assert c.get("/api/triage/collections", headers=_hdr(pid)).json()[0]["papers"] == 2
    assert c.get("/api/triage/watches", headers=_hdr(pid)).json()[0]["schedule"] == "weekly"


def test_seed_demo_and_static_paths(tmp_path):
    from canon.demo_build import build_demo_db
    from canon.features.triage import static_paths
    from canon.features.projects import ensure_default_project

    eng = dbmod.make_engine(f"sqlite:///{build_demo_db(tmp_path / 'demo.db')}")
    with dbmod.sessionmaker(bind=eng)() as s:
        pid = ensure_default_project(s).id
        run = s.scalar(select(__import__("canon.features.triage.models", fromlist=["TriageRun"]).TriageRun))
        assert run and run.paper_count > 0 and json.loads(run.relevance)["question"]
        assert s.scalar(select(Watch)).last_checked is None
        paths = static_paths(s, pid)
        assert "/triage/options" in paths and f"/triage/runs/{run.id}" in paths and "/triage/collections/1" in paths
        assert any(p.startswith("/triage/coverage/thinker/") for p in paths)
    eng.dispose()
