"""Compare thinkers: shared persons, hubs, only-X lists, Jaccard, intersections, aligned usage, filters, static demo."""
import pytest

H = lambda pid: {"X-Canon-Project": str(pid)}  # noqa: E731


@pytest.fixture()
def loaded(client):
    client.post("/api/ingest/sample")
    return client


def tid(client, surname):
    return next(t["id"] for t in client.get("/api/thinkers").json() if t["name"].startswith(surname))


def test_two_way_comparison(loaded):
    c = loaded
    a, b = tid(c, "Thornfield"), tid(c, "Okafor")
    r = c.get("/api/compare", params={"thinkers": f"{a},{b}"}).json()
    assert r["ids"] == [a, b] and [t["id"] for t in r["thinkers"]] == [a, b]
    assert r["totals"]["shared"] == len(r["shared"]) == 12
    # shared table: ordered by Min then Sum, with per-thinker events and texts
    mins = [(x["min"], x["sum"]) for x in r["shared"]]
    assert mins == sorted(mins, reverse=True)
    row = r["shared"][0]
    assert row["min"] == min(p["events"] for p in row["per_thinker"]) and row["sum"] == sum(p["events"] for p in row["per_thinker"])
    assert row["name"] and "held" in row and "known" in row and row["per_thinker"][0]["texts"] >= 1
    import math
    assert row["log_ratio"] == pytest.approx(math.log10(row["per_thinker"][0]["events"] / row["per_thinker"][1]["events"]), abs=1e-3)
    # self-citations are left out and reported
    sc = {x["thinker_id"]: x["events"] for x in r["self_citations"]}
    assert sc[a] == 7 and sc[b] == 0
    assert all("Thornfield" not in x["name"] for x in r["only"][1]["persons"] + r["shared"][:0])
    # mutual citation hubs: Okafor cites Thornfield 21 times in 4 texts; Thornfield never cites Okafor
    mut = {(m["from"], m["to"]): m for m in r["mutual"]}
    assert mut[(b, a)]["events"] == 21 and mut[(b, a)]["texts"] == 4 and mut[(a, b)]["events"] == 0
    # Jaccard
    assert r["jaccard"]["persons"][0][1] == pytest.approx(12 / r["totals"]["union"], abs=1e-3)
    assert r["jaccard"]["works"][0][1] == pytest.approx(r["totals"]["shared_works"] / r["totals"]["union_works"], abs=1e-3)
    assert r["shared_works"][0]["title"] and r["shared_works"][0]["year"] and r["shared_works"][0]["per_thinker"][0]["events"] >= 1
    # only lists exclude the other side and the hubs; ordered by deepest engagement then events
    shared_ids = {x["person_id"] for x in r["shared"]}
    for side in r["only"]:
        assert shared_ids.isdisjoint(p["person_id"] for p in side["persons"])
        ws = [(p["weight"], p["events"]) for p in side["persons"]]
        assert ws == sorted(ws, reverse=True)
    assert sum(x["size"] for x in r["intersections"]) == r["totals"]["union"]
    assert {tuple(x["members"]) for x in r["intersections"]} == {(a,), (b,), (a, b)}


def test_depth_comes_from_engagement_judgments(loaded):
    c = loaded
    a, b = tid(c, "Thornfield"), tid(c, "Okafor")
    before = c.get("/api/compare", params={"thinkers": f"{a},{b}"}).json()
    # ingest already ran the free rule-based assessment
    assert all(p["depth"] != "not_assessed" for p in before["shared"][0]["per_thinker"])
    for t in (a, b):
        c.post(f"/api/engagement/thinkers/{t}/run", json={})
    after = c.get("/api/compare", params={"thinkers": f"{a},{b}"}).json()
    assert all(p["depth"] != "not_assessed" for p in after["shared"][0]["per_thinker"])
    assert after["thinkers"][0]["assessed"] > 0
    w = [p["weight"] for p in after["only"][0]["persons"]]
    assert w == sorted(w, reverse=True) and w[0] > w[-1]


def test_n_way_matrix_and_intersections(loaded):
    c = loaded
    ids = [t["id"] for t in c.get("/api/thinkers").json()]
    r = c.get("/api/compare", params={"thinkers": ",".join(map(str, ids))}).json()
    assert len(r["jaccard"]["persons"]) == 4 and all(r["jaccard"]["persons"][i][i] == 1.0 for i in range(4))
    assert r["jaccard"]["persons"] == [list(x) for x in zip(*r["jaccard"]["persons"])]  # symmetric
    assert sum(x["size"] for x in r["intersections"]) == r["totals"]["union"]
    everyone = next(x for x in r["intersections"] if len(x["members"]) == 4)
    assert everyone["size"] == r["totals"]["shared"] and everyone["examples"]
    assert "log_ratio" not in r["shared"][0] and len(r["shared"][0]["per_thinker"]) == 4


def test_filters_and_validation(loaded):
    c = loaded
    a, b = tid(c, "Thornfield"), tid(c, "Okafor")
    full = c.get("/api/compare", params={"thinkers": f"{a},{b}"}).json()
    strict = c.get("/api/compare", params={"thinkers": f"{a},{b}", "min_events": 3}).json()
    assert strict["totals"]["shared"] < full["totals"]["shared"] and all(x["min"] >= 3 for x in strict["shared"])
    late = c.get("/api/compare", params={"thinkers": f"{a},{b}", "year_from": 2005}).json()
    assert late["thinkers"][0]["events"] < full["thinkers"][0]["events"]
    only_notes = c.get("/api/compare", params={"thinkers": f"{a},{b}", "locations": "footnote"}).json()
    assert only_notes["thinkers"][0]["events"] < full["thinkers"][0]["events"]
    assert c.get("/api/compare", params={"thinkers": str(a)}).status_code == 400
    assert c.get("/api/compare", params={"thinkers": f"{a},{a}"}).status_code == 400
    assert c.get("/api/compare", params={"thinkers": "1,2,3,4,5,6,7"}).status_code == 400
    assert c.get("/api/compare", params={"thinkers": f"{a},999"}).status_code == 404


def test_project_scoping(loaded):
    c = loaded
    a, b = tid(c, "Thornfield"), tid(c, "Okafor")
    p = c.post("/api/projects", json={"name": "Only Thornfield", "thinker_ids": [a]}).json()
    assert c.get("/api/compare", params={"thinkers": f"{a},{b}"}, headers=H(p["id"])).status_code == 404
    q = c.post("/api/projects", json={"name": "Both", "thinker_ids": [a, b]}).json()
    assert c.get("/api/compare", params={"thinkers": f"{a},{b}"}, headers=H(q["id"])).status_code == 200


def test_aligned_usage(loaded):
    c = loaded
    a, b = tid(c, "Thornfield"), tid(c, "Okafor")
    shared = c.get("/api/compare", params={"thinkers": f"{a},{b}"}).json()["shared"]
    pid = shared[0]["person_id"]
    u = c.get("/api/compare/usage", params={"thinkers": f"{a},{b}", "person": pid}).json()
    assert u["person"]["id"] == pid and [t["thinker_id"] for t in u["thinkers"]] == [a, b]
    assert u["thinkers"][0]["events"] == shared[0]["per_thinker"][0]["events"] and u["thinkers"][0]["contexts"][0]["snippet"]
    assert "printed_page" in u["thinkers"][0]["contexts"][0]
    pair = u["pairs"][0]
    assert -1 <= pair["score"] <= 1 and pair["label"] in ("very similar", "related", "different")
    assert len(pair["most"]) >= 1 and pair["most"][0]["score"] >= pair["least"][0]["score"]
    ids = {cx["event_id"] for t in u["thinkers"] for cx in t["contexts"]}
    assert pair["most"][0]["a_event"] in ids and pair["most"][0]["b_event"] in ids
    assert u["embedding"]["model"] == "hash-768" and not u["embedding"]["semantic"] and "wording" in u["embedding"]["note"]
    again = c.get("/api/compare/usage", params={"thinkers": f"{a},{b}", "person": pid}).json()
    assert again["pairs"][0]["score"] == pair["score"]  # stored vectors give the same score
    n3 = c.get("/api/compare/usage", params={"thinkers": f"{a},{b},{tid(c, 'Vance')}", "person": pid}).json()
    assert len(n3["pairs"]) == 3
    assert c.get("/api/compare/usage", params={"thinkers": f"{a},{b}", "person": 99999}).status_code == 404


def test_identical_usage_scores_one(loaded):
    c = loaded
    a, b = tid(c, "Thornfield"), tid(c, "Okafor")
    from canon import db as dbmod
    from canon.features.compare import service
    from canon.features.projects import current_project  # noqa: F401
    from canon.models import Thinker
    from canon.api import Filters
    from canon.features.projects import Project
    pid = c.get("/api/compare", params={"thinkers": f"{a},{b}"}).json()["shared"][0]["person_id"]
    with dbmod.SessionLocal() as s:
        t = s.get(Thinker, a)
        u = service.usage(s, s.get(Project, c.get("/api/projects/current").json()["id"]), [t, t], pid, Filters())
    assert u["pairs"][0]["score"] == pytest.approx(1.0, abs=1e-4) and u["pairs"][0]["label"] == "very similar"


def test_static_paths_and_seed(loaded):
    from canon import db as dbmod
    from canon.features import compare
    c = loaded
    pid = c.get("/api/projects/current").json()["id"]
    with dbmod.SessionLocal() as s:
        paths = compare.static_paths(s, pid)
        pairs = compare.default_pairs(s, pid)
    ts = sorted(c.get("/api/thinkers").json(), key=lambda t: (-t["events"], t["id"]))
    q = "min_events=1&top=60&rank=events&self=false"
    # suggested pairs come from the project's own thinkers by citation count, never from hard-coded names
    assert pairs == [[ts[0]["id"], ts[1]["id"]], [ts[2]["id"], ts[3]["id"]]]
    assert f"/compare?thinkers={ts[0]['id']},{ts[1]['id']}&{q}" in paths
    assert sum(p.startswith("/compare/usage") for p in paths) >= 10
    assert all(c.get("/api" + p).status_code == 200 for p in paths)



def test_semantic_sample_presets_only_with_sample(client):
    """Example searches written for the sample corpus appear only when the sample is loaded."""
    slugs = lambda: {p["slug"] for p in client.get("/api/semantic/presets").json()["presets"]}  # noqa: E731
    assert "credit-as-obligation" not in slugs()
    client.post("/api/ingest/sample")
    assert "credit-as-obligation" in slugs()
