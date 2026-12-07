"""Collaboration: roles, invites, bootstrap, comments and suggestions, share links, sync, folders."""
import json

import httpx
import pytest
from sqlalchemy import Column, Integer, String
from sqlalchemy.orm import Session


@pytest.fixture()
def local(tmp_path, monkeypatch):
    """A client that looks like it is on the same machine (bootstrap only works from there)."""
    from fastapi.testclient import TestClient
    from canon import db as dbmod
    from canon.api import app

    eng = dbmod.make_engine(f"sqlite:///{tmp_path/'l.db'}")
    monkeypatch.setattr(dbmod, "engine", eng)
    dbmod.SessionLocal.configure(bind=eng)
    with TestClient(app, client=("127.0.0.1", 5000)) as c:
        yield c


def H(token, pid=None):
    h = {"Authorization": f"Bearer {token}"}
    if pid:
        h["X-Canon-Project"] = str(pid)
    return h


def setup_team(c):
    """Admin plus an editor and a viewer on a second project 'Shared'."""
    admin = c.post("/api/collab/bootstrap", json={"name": "Ada Admin"}).json()["token"]
    proj = c.post("/api/projects", json={"name": "Shared"}, headers=H(admin)).json()
    out = {"admin": admin, "pid": proj["id"]}
    for role in ("editor", "viewer"):
        inv = c.post("/api/collab/invites", json={"role": role}, headers=H(admin, proj["id"])).json()
        j = c.post("/api/collab/join", json={"token": inv["token"], "name": role.title()}).json()
        out[role] = j["token"]
    return out


def test_single_user_needs_no_token(client):
    st = client.get("/api/collab/status").json()
    assert st["mode"] == "single" and not st["auth_enabled"]
    assert client.get("/api/projects").status_code == 200
    assert client.post("/api/projects", json={"name": "x"}).status_code == 200
    me = client.get("/api/collab/me").json()
    assert me["signed_in"] and me["role"] == "owner" and me["user"] is None
    assert client.post("/api/collab/invites", json={"role": "viewer"}).status_code == 400  # needs multi-user mode


def test_bootstrap_once_and_only_localhost(client, local):
    assert client.get("/api/collab/status").json()["can_bootstrap"] is False  # "testclient" is not localhost
    assert client.post("/api/collab/bootstrap", json={"name": "X"}).status_code == 403
    assert local.get("/api/collab/status").json()["can_bootstrap"] is True
    # behind a proxy the peer address means nothing
    assert local.post("/api/collab/bootstrap", json={"name": "X"}, headers={"X-Forwarded-For": "8.8.8.8"}).status_code == 403
    r = local.post("/api/collab/bootstrap", json={"name": "Ada Admin", "email": "ada@example.org"})
    assert r.status_code == 200
    tok = r.json()["token"]
    assert r.json()["user"]["is_admin"]
    assert local.post("/api/collab/bootstrap", json={"name": "Again"}).status_code == 409
    # now a token is needed
    assert local.get("/api/projects").status_code == 401
    assert local.get("/api/projects", headers=H("wrong")).status_code == 401
    projs = local.get("/api/projects", headers=H(tok)).json()
    assert projs and local.get("/api/collab/me", headers=H(tok)).json()["user"]["name"] == "Ada Admin"
    assert local.get("/api/collab/status").json()["mode"] == "multi"
    # only a hash is stored
    from canon import db as dbmod
    from canon.features.collab.models import User
    with dbmod.SessionLocal() as s:
        u = s.query(User).one()
        assert tok not in (u.token_hash, u.name) and len(u.token_hash) == 64
    # back to single-user
    assert local.post("/api/collab/disable", headers=H(tok)).json()["mode"] == "single"
    assert local.get("/api/projects").status_code == 200


def test_roles_enforced(local):
    t = setup_team(local)
    pid, h = t["pid"], lambda k: H(t[k], t["pid"])
    # viewer: read yes, write no
    assert local.get("/api/views", headers=h("viewer")).status_code == 200
    assert local.post("/api/views", json={"name": "v", "route": "#/x"}, headers=h("viewer")).status_code in (403,)
    # editor: read + write
    assert local.post("/api/views", json={"name": "v", "route": "#/x"}, headers=h("editor")).status_code == 200
    # editor can't manage the project, members, invites or sharing
    assert local.patch(f"/api/projects/{pid}", json={"name": "Hijack"}, headers=h("editor")).status_code == 403
    assert local.delete(f"/api/projects/{pid}", headers=h("editor")).status_code == 403
    assert local.patch(f"/api/projects/{pid}", json={"autopilot": True}, headers=h("editor")).status_code == 403
    assert local.post("/api/collab/invites", json={"role": "viewer"}, headers=h("editor")).status_code == 403
    assert local.get("/api/collab/invites", headers=h("editor")).status_code == 403
    assert local.post("/api/collab/shares", json={"kind": "view", "title": "t"}, headers=h("editor")).status_code == 403
    assert local.get("/api/collab/members", headers=h("editor")).status_code == 200
    # editors and viewers can't open the settings; the admin can
    assert local.get("/api/integrations", headers=h("editor")).status_code == 403
    assert local.get("/api/integrations", headers=H(t["admin"])).status_code == 200
    # a viewer can't use global writes either; neither can they see projects they're not in
    assert local.post("/api/ingest/sample", headers=h("viewer")).status_code == 403
    default = [p for p in local.get("/api/projects", headers=H(t["admin"])).json() if p["is_default"]][0]["id"]
    assert local.get("/api/views", headers=H(t["editor"], default)).status_code == 403
    assert default not in [p["id"] for p in local.get("/api/projects", headers=H(t["editor"])).json()]
    # owner can
    assert local.patch(f"/api/projects/{pid}", json={"name": "Renamed"}, headers=H(t["admin"], pid)).status_code == 200
    # promote the editor to owner; now they can invite
    uid = [m for m in local.get("/api/collab/members", headers=h("editor")).json() if m["name"] == "Editor"][0]["user_id"]
    assert local.put(f"/api/collab/members/{uid}", json={"role": "owner"}, headers=H(t["admin"], pid)).status_code == 200
    assert local.post("/api/collab/invites", json={"role": "viewer"}, headers=h("editor")).status_code == 200
    assert local.put(f"/api/collab/members/{uid}", json={"role": "boss"}, headers=H(t["admin"], pid)).status_code == 400


def test_members_and_invites(local):
    t = setup_team(local)
    adm = H(t["admin"], t["pid"])
    members = local.get("/api/collab/members", headers=adm).json()
    assert {m["name"]: m["role"] for m in members} == {"Ada Admin": "owner", "Editor": "editor", "Viewer": "viewer"}
    # the last owner can't be demoted or removed
    aid = [m for m in members if m["name"] == "Ada Admin"][0]["user_id"]
    assert local.put(f"/api/collab/members/{aid}", json={"role": "viewer"}, headers=adm).status_code == 400
    assert local.delete(f"/api/collab/members/{aid}", headers=adm).status_code == 400
    # invites are single-use
    inv = local.post("/api/collab/invites", json={"role": "editor"}, headers=adm).json()
    assert inv["link"].startswith("#/join?token=")
    assert local.post("/api/collab/join", json={"token": inv["token"], "name": "N"}).status_code == 200
    assert local.post("/api/collab/join", json={"token": inv["token"], "name": "M"}).status_code == 400
    assert local.post("/api/collab/join", json={"token": "nope", "name": "M"}).status_code == 400
    assert local.post("/api/collab/join", json={"token": local.post("/api/collab/invites", json={}, headers=adm).json()["token"]}).status_code == 400  # no name
    states = [i["state"] for i in local.get("/api/collab/invites", headers=adm).json()]
    assert "used" in states and "token" not in local.get("/api/collab/invites", headers=adm).json()[0]
    # revoke
    inv2 = local.post("/api/collab/invites", json={"role": "viewer"}, headers=adm).json()
    local.delete(f"/api/collab/invites/{inv2['id']}", headers=adm)
    assert local.post("/api/collab/join", json={"token": inv2["token"], "name": "Z"}).status_code == 400
    # expiry
    from canon import db as dbmod
    from canon.features.collab.models import Invite
    from datetime import datetime, timedelta, timezone
    inv3 = local.post("/api/collab/invites", json={"role": "viewer"}, headers=adm).json()
    with dbmod.SessionLocal() as s:
        s.get(Invite, inv3["id"]).expires_at = datetime.now(timezone.utc) - timedelta(days=1)
        s.commit()
    assert local.post("/api/collab/join", json={"token": inv3["token"], "name": "Late"}).status_code == 400
    # removing a member cuts access
    eid = [m for m in local.get("/api/collab/members", headers=adm).json() if m["name"] == "Editor"][0]["user_id"]
    assert local.delete(f"/api/collab/members/{eid}", headers=adm).status_code == 200
    assert local.get("/api/views", headers=H(t["editor"], t["pid"])).status_code == 403
    # activity was logged
    acts = [a["action"] for a in local.get("/api/collab/activity", headers=adm).json()]
    assert "member.joined" in acts and "member.removed" in acts and "invite.created" in acts
    # a signed-in user can accept an invite into another project, keeping their token
    other = local.post("/api/projects", json={"name": "Other"}, headers=H(t["admin"])).json()
    inv4 = local.post("/api/collab/invites", json={"role": "viewer"}, headers=H(t["admin"], other["id"])).json()
    j = local.post("/api/collab/join", json={"token": inv4["token"]}, headers=H(t["viewer"])).json()
    assert j["token"] is None and j["project"]["id"] == other["id"]
    assert local.get("/api/views", headers=H(t["viewer"], other["id"])).status_code == 200
    # token rotation
    new = local.post("/api/collab/me/token", headers=H(t["viewer"])).json()["token"]
    assert local.get("/api/collab/me", headers=H(t["viewer"])).json()["signed_in"] is False
    assert local.get("/api/collab/me", headers=H(new)).json()["signed_in"] is True


def test_comments_threads_and_permissions(local):
    t = setup_team(local)
    ed, vw = H(t["editor"], t["pid"]), H(t["viewer"], t["pid"])
    c = local.post("/api/collab/comments", json={"entity": "thinker", "entity_id": 3, "body": "First"}, headers=ed).json()
    assert c["author"] == "Editor"
    r = local.post("/api/collab/comments", json={"entity": "thinker", "entity_id": "3", "body": "Reply", "parent_id": c["id"]}, headers=ed).json()
    assert r["parent_id"] == c["id"]
    assert local.post("/api/collab/comments", json={"entity": "thinker", "entity_id": 4, "body": "x", "parent_id": c["id"]}, headers=ed).status_code == 400
    assert local.post("/api/collab/comments", json={"entity": "thinker", "entity_id": 3, "body": " "}, headers=ed).status_code == 400
    assert local.post("/api/collab/comments", json={"entity": "Bad Name", "entity_id": 3, "body": "x"}, headers=ed).status_code == 400
    assert local.post("/api/collab/comments", json={"entity": "thinker", "entity_id": 3, "body": "x"}, headers=vw).status_code == 403
    lst = local.get("/api/collab/comments", params={"entity": "thinker", "entity_id": 3}, headers=vw).json()
    assert [x["body"] for x in lst] == ["First", "Reply"]
    assert local.get("/api/collab/comments", params={"entity": "thinker", "entity_id": 4}, headers=vw).json() == []
    # only the author edits; an owner can delete
    assert local.patch(f"/api/collab/comments/{c['id']}", json={"body": "Edited"}, headers=ed).json()["edited_at"]
    assert local.patch(f"/api/collab/comments/{c['id']}", json={"body": "Hack"}, headers=H(t["admin"], t["pid"])).status_code == 403
    assert local.patch(f"/api/collab/comments/{c['id']}", json={"resolved": True}, headers=H(t["admin"], t["pid"])).json()["resolved"]
    assert local.delete(f"/api/collab/comments/{r['id']}", headers=H(t["admin"], t["pid"])).status_code == 200
    # comments are scoped to their project
    assert local.get("/api/collab/comments", headers=H(t["admin"])).json() == []


class FakeMemo:  # declared lazily in the fixture below
    pass


@pytest.fixture()
def fake_memo(client):
    from canon import db as dbmod
    from canon.db import Base
    from canon.features.collab import comments

    class Memo(Base):
        __tablename__ = "fake_memos"
        __table_args__ = {"extend_existing": True}
        id = Column(Integer, primary_key=True)
        project_id = Column(Integer)
        body = Column(String)
        title = Column(String)

    Base.metadata.create_all(dbmod.engine, tables=[Memo.__table__])
    old = comments.TARGETS.get("memo")
    comments.register_target("memo", lambda: Memo, ("body",))
    yield Memo
    comments.TARGETS["memo"] = old


def test_suggestions_accept_reject(client, fake_memo):
    from canon import db as dbmod
    pid = client.get("/api/projects/current").json()["id"]
    with dbmod.SessionLocal() as s:
        m = fake_memo(project_id=pid, body="Rent is a tax.", title="t")
        s.add(m)
        s.commit()
        mid = m.id
    sug = {"field": "body", "original": "Rent is a tax.", "proposed": "Rent is a claim on surplus."}
    c = client.post("/api/collab/comments", json={"entity": "memo", "entity_id": mid, "body": "Sharper?", "suggestion": sug}).json()
    assert c["suggestion"]["proposed"].startswith("Rent is a claim") and c["suggestion_status"] == "pending"
    # field must be allowed; entity must take suggestions
    assert client.post("/api/collab/comments", json={"entity": "memo", "entity_id": mid, "suggestion": {**sug, "field": "title"}}).status_code == 400
    assert client.post("/api/collab/comments", json={"entity": "thinker", "entity_id": 1, "suggestion": sug}).status_code == 400
    # the text changed meanwhile: conflict unless forced
    with dbmod.SessionLocal() as s:
        s.get(fake_memo, mid).body = "Rent is a levy."
        s.commit()
    assert client.post(f"/api/collab/comments/{c['id']}/accept").status_code == 409
    done = client.post(f"/api/collab/comments/{c['id']}/accept", json={"force": True}).json()
    assert done["suggestion_status"] == "accepted" and done["resolved"]
    with dbmod.SessionLocal() as s:
        assert s.get(fake_memo, mid).body == "Rent is a claim on surplus."
    assert client.post(f"/api/collab/comments/{c['id']}/accept").status_code == 409  # already decided
    c2 = client.post("/api/collab/comments", json={"entity": "memo", "entity_id": mid, "suggestion": {**sug, "original": "Rent is a claim on surplus.", "proposed": "x"}}).json()
    assert client.post(f"/api/collab/comments/{c2['id']}/reject").json()["suggestion_status"] == "rejected"
    with dbmod.SessionLocal() as s:
        assert s.get(fake_memo, mid).body == "Rent is a claim on surplus."
    c3 = client.post("/api/collab/comments", json={"entity": "memo", "entity_id": 9999, "suggestion": sug}).json()
    assert client.post(f"/api/collab/comments/{c3['id']}/accept").status_code == 404
    plain = client.post("/api/collab/comments", json={"entity": "memo", "entity_id": mid, "body": "just a note"}).json()
    assert client.post(f"/api/collab/comments/{plain['id']}/accept").status_code == 400


def test_suggestion_target_unavailable_is_400(client):
    from canon.features.collab import comments
    comments.TARGETS["memo"] = (lambda: None, ("body",))  # the memos feature isn't installed
    try:
        sug = {"field": "body", "original": "a", "proposed": "b"}
        c = client.post("/api/collab/comments", json={"entity": "memo", "entity_id": 1, "suggestion": sug}).json()
        r = client.post(f"/api/collab/comments/{c['id']}/accept")
        assert r.status_code == 400 and "not available" in r.json()["detail"]
    finally:
        comments.TARGETS["memo"] = (comments._lazy("canon.features.memos", "Memo"), ("body",))


def test_share_links_snapshot_html_and_gallery(local):
    t = setup_team(local)
    adm = H(t["admin"], t["pid"])
    snap = {"persons": [{"name": "Polanyi <b>", "events": 9, "texts": 3, "first_year": 1944},
                        {"name": "Weber", "events": 4, "texts": 2, "first_year": 1922}], "note": "</script><b>x"}
    s = local.post("/api/collab/shares", json={"kind": "universe", "title": "My universe", "snapshot": snap, "scope": "public"}, headers=adm).json()
    link = local.post("/api/collab/shares", json={"kind": "triage", "title": "Triage", "snapshot": [{"a": 1}], "scope": "link"}, headers=adm).json()
    priv = local.post("/api/collab/shares", json={"kind": "view", "title": "Mine", "snapshot": {}, "scope": "private"}, headers=adm).json()
    assert local.post("/api/collab/shares", json={"kind": "nonsense", "title": "x"}, headers=adm).status_code == 400
    # public endpoint: no token needed, even in multi-user mode
    pub = local.get(f"/api/share/{s['token']}")
    assert pub.status_code == 200 and pub.json()["snapshot"]["persons"][1]["name"] == "Weber" and pub.json()["kind"] == "universe"
    assert local.get(f"/api/share/{link['token']}").status_code == 200
    # private: members only
    assert local.get(f"/api/share/{priv['token']}").status_code == 404
    assert local.get(f"/api/share/{priv['token']}", headers=H(t["viewer"])).status_code == 200
    assert local.get("/api/share/unknown").status_code == 404
    # gallery lists only public ones
    assert [g["title"] for g in local.get("/api/share/gallery").json()] == ["My universe"]
    assert "snapshot" not in local.get("/api/share/gallery").json()[0]
    # html is self-contained and safe
    page = local.get(f"/api/share/{s['token']}/html")
    assert page.headers["content-type"].startswith("text/html")
    body = page.text
    assert "<svg" not in body.split("<script")[0] and 'id="data"' in body and "createElementNS" in body
    assert "</script><b>x" not in body and "Polanyi &lt;b&gt;" not in body  # data is JSON-escaped, not inlined as markup
    assert "http://" not in body.replace("http://www.w3.org/2000/svg", "")
    dl = local.post("/api/collab/html", json={"title": "Unshared", "kind": "universe", "snapshot": snap}, headers=adm)
    assert dl.status_code == 200 and "Unshared" in dl.text
    # revoke, expire
    local.patch(f"/api/collab/shares/{s['id']}", json={"revoked": True}, headers=adm)
    assert local.get(f"/api/share/{s['token']}").status_code == 404
    assert local.get("/api/share/gallery").json() == []
    local.patch(f"/api/collab/shares/{link['id']}", json={"scope": "public"}, headers=adm)
    assert len(local.get("/api/share/gallery").json()) == 1
    assert local.delete(f"/api/collab/shares/{link['id']}", headers=adm).status_code == 200
    # viewers don't see tokens in the list
    lst = local.get("/api/collab/shares", headers=H(t["viewer"], t["pid"])).json()
    assert lst and all("token" not in x for x in lst)
    assert local.get("/api/collab/shares", headers=adm).json()[0]["token"]


def test_share_view_counts_and_expiry(client):
    s = client.post("/api/collab/shares", json={"kind": "view", "title": "T", "snapshot": {"k": 1}, "days": 1}).json()
    client.get(f"/api/share/{s['token']}")
    client.get(f"/api/share/{s['token']}")
    assert client.get("/api/collab/shares").json()[0]["views"] == 2
    from canon import db as dbmod
    from canon.features.collab.models import ShareLink
    from datetime import datetime, timedelta, timezone
    with dbmod.SessionLocal() as sess:
        sess.get(ShareLink, s["id"]).expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
        sess.commit()
    assert client.get(f"/api/share/{s['token']}").status_code == 404
    assert client.get("/api/collab/shares").json()[0]["state"] == "expired"


# ---------------------------------------------------------------- sync

def _remote_app(tmp_path, monkeypatch, name):
    """A second Canon install (own database) behind a MockTransport handler."""
    from fastapi.testclient import TestClient
    from canon import db as dbmod
    from canon.api import app

    eng = dbmod.make_engine(f"sqlite:///{tmp_path/name}")
    return eng, app, TestClient


def test_sync_push_pull_with_mocked_http(client, web, tmp_path, monkeypatch):
    from canon import db as dbmod
    from canon.api import app
    from fastapi.testclient import TestClient

    client.post("/api/ingest/sample")
    tid = client.get("/api/thinkers").json()[0]["id"]
    client.post("/api/collab/comments", json={"entity": "thinker", "entity_id": tid, "body": "Check chapter 3"})
    pid = client.get("/api/projects/current").json()["id"]

    remote_engine = dbmod.make_engine(f"sqlite:///{tmp_path/'remote.db'}")
    dbmod.Base.metadata.create_all(remote_engine)
    local_engine = dbmod.engine
    sent = []

    def to_remote(request: httpx.Request):
        """Run the request against the 'other' Canon: swap the engine in for the duration of the call."""
        sent.append((request.method, request.url.path))
        dbmod.SessionLocal.configure(bind=remote_engine)
        monkeypatch.setattr(dbmod, "engine", remote_engine)
        try:
            with TestClient(app) as rc:
                r = rc.request(request.method, request.url.path + ("?" + request.url.query.decode() if request.url.query else ""),
                               content=request.content, headers={"content-type": "application/json"})
            return httpx.Response(r.status_code, content=r.content, headers={"content-type": "application/json"})
        finally:
            dbmod.SessionLocal.configure(bind=local_engine)
            monkeypatch.setattr(dbmod, "engine", local_engine)

    web.add("canon-b.example.org", to_remote)
    r = client.post("/api/collab/sync", json={"base_url": "https://canon-b.example.org/", "name": "Laptop"}).json()
    assert r["status"] == "never" and r["base_url"] == "https://canon-b.example.org" and not r["token_set"]
    assert client.post("/api/collab/sync", json={"base_url": "ftp://x"}).status_code == 400

    out = client.post(f"/api/collab/sync/{r['id']}/push").json()
    assert out["status"] == "ok" and out["created_remote"] is True and out["last_pushed_at"]
    assert ("POST", "/api/sync/receive") in sent
    # the remote now holds the project, with its comment
    with dbmod.sessionmaker(bind=remote_engine)() as rs:
        from canon.features.projects import Project
        names = [p.name for p in rs.query(Project)]
        assert "My research" in names and len(names) == 2

    # edit locally, push again: the remote project is replaced, not duplicated
    client.post("/api/collab/comments", json={"entity": "thinker", "entity_id": tid, "body": "Second note"})
    out = client.post(f"/api/collab/sync/{r['id']}/push").json()
    assert out["created_remote"] is False
    with dbmod.sessionmaker(bind=remote_engine)() as rs:
        from canon.features.collab.models import Comment
        assert len(rs.query(Project).all()) == 2
        assert sorted(c.body for c in rs.query(Comment)) == ["Check chapter 3", "Second note"]

    # pulling needs confirmation, then replaces local data with the remote's
    assert client.post(f"/api/collab/sync/{r['id']}/pull", json={}).status_code == 400
    with dbmod.sessionmaker(bind=remote_engine)() as rs:
        for c in rs.query(Comment).all():
            if c.body == "Second note":
                rs.delete(c)
        rs.commit()
    out = client.post(f"/api/collab/sync/{r['id']}/pull", json={"confirm": True}).json()
    assert out["status"] == "ok" and out["last_pulled_at"]
    bodies = [c["body"] for c in client.get("/api/collab/comments").json()]
    assert bodies == ["Check chapter 3"]
    assert client.get("/api/projects/current").json()["id"] == pid  # same project id throughout
    assert len(client.get("/api/projects").json()) == 1

    # an unreachable or refusing server is reported, not raised
    web.add("canon-c.example.org", lambda req: (401, {"detail": "sign in required"}))
    r2 = client.post("/api/collab/sync", json={"base_url": "https://canon-c.example.org", "token": "t"}).json()
    assert client.post(f"/api/collab/sync/{r2['id']}/push").status_code == 502
    assert "401" in [x for x in client.get("/api/collab/sync").json() if x["id"] == r2["id"]][0]["last_error"]
    assert "token" not in client.get("/api/collab/sync").json()[0]
    # offline mode is respected
    from canon.integrations import config
    config.save({"CANON_OFFLINE": "1"})
    assert client.post(f"/api/collab/sync/{r['id']}/push").status_code == 503
    assert client.delete(f"/api/collab/sync/{r2['id']}").status_code == 200


def test_folder_export_import(client, tmp_path):
    client.post("/api/ingest/sample")
    tid = client.get("/api/thinkers").json()[0]["id"]
    client.post("/api/collab/comments", json={"entity": "thinker", "entity_id": tid, "body": "In a folder"})
    folder = tmp_path / "Dropbox" / "canon"
    r = client.post("/api/collab/folder/export", json={"path": str(folder)}).json()
    assert r["file"].endswith(".canon-project.json") and r["bytes"] > 100
    data = json.loads(open(r["file"]).read())
    assert data["format"] == "canon-project/1" and data["sync_uid"]

    # import where the identity matches: replaced in place
    client.post("/api/collab/comments", json={"entity": "thinker", "entity_id": tid, "body": "Local only"})
    res = client.post("/api/collab/folder/import", json={"path": str(folder)}).json()["results"]
    assert res[0]["created"] is False
    assert [c["body"] for c in client.get("/api/collab/comments").json()] == ["In a folder"]
    assert len(client.get("/api/projects").json()) == 1

    # a file from elsewhere (unknown identity) becomes a new project
    data["sync_uid"] = "f" * 32
    data["project"]["name"] = "From a colleague"
    (folder / "colleague.canon-project.json").write_text(json.dumps(data))
    res = client.post("/api/collab/folder/import", json={"path": str(folder / "colleague.canon-project.json")}).json()["results"]
    assert res[0]["created"] is True
    assert "From a colleague" in [p["name"] for p in client.get("/api/projects").json()]
    # errors are per file
    (folder / "broken.canon-project.json").write_text("{nope")
    res = client.post("/api/collab/folder/import", json={"path": str(folder)}).json()["results"]
    assert any("error" in x for x in res)
    assert client.post("/api/collab/folder/import", json={"path": str(tmp_path / "empty")}).status_code == 404
    assert client.post("/api/collab/folder/import", json={"path": ""}).status_code == 400


def test_folder_routes_need_admin(local, tmp_path):
    t = setup_team(local)
    r = local.post("/api/collab/folder/export", json={"path": str(tmp_path / "x")}, headers=H(t["editor"], t["pid"]))
    assert r.status_code == 403
    r = local.post("/api/collab/folder/import", json={"path": str(tmp_path)}, headers=H(t["editor"], t["pid"]))
    assert r.status_code == 403


def test_comments_export_import_roundtrip(client):
    client.post("/api/ingest/sample")
    tid = client.get("/api/thinkers").json()[0]["id"]
    a = client.post("/api/collab/comments", json={"entity": "thinker", "entity_id": tid, "body": "Top"}).json()
    client.post("/api/collab/comments", json={"entity": "thinker", "entity_id": tid, "body": "Reply", "parent_id": a["id"]})
    client.post("/api/collab/comments", json={"entity": "memo", "entity_id": 5, "body": "unportable"})
    pid = client.get("/api/projects/current").json()["id"]
    data = client.get(f"/api/projects/{pid}/export").json()
    assert len(data["features"]["collab"]["comments"]) == 2
    new = client.post("/api/projects/import", json={"data": data, "name": "Copy"}).json()["project"]
    got = client.get("/api/collab/comments", headers={"X-Canon-Project": str(new["id"])}).json()
    assert [c["body"] for c in got] == ["Top", "Reply"] and got[1]["parent_id"] == got[0]["id"]
    assert client.get("/api/collab/comments", params={"entity": "memo", "entity_id": 5}, headers={"X-Canon-Project": str(new["id"])}).json() == []
    # deleting the project removes everything attached to it
    client.delete(f"/api/projects/{new['id']}")


def test_imported_and_created_projects_belong_to_their_creator(local):
    t = setup_team(local)
    ed = H(t["editor"])
    p = local.post("/api/projects", json={"name": "Editor's own"}, headers=ed).json()
    me = local.get("/api/collab/me", headers=H(t["editor"], p["id"])).json()
    assert me["role"] == "owner"
    dup = local.post(f"/api/projects/{p['id']}/duplicate", headers=H(t["editor"], p["id"])).json()["project"]
    assert local.get("/api/collab/me", headers=H(t["editor"], dup["id"])).json()["role"] == "owner"
    # importing is for administrators
    data = local.get(f"/api/projects/{p['id']}/export", headers=H(t["editor"], p["id"])).json()
    assert local.post("/api/projects/import", json={"data": data}, headers=ed).status_code == 403
    assert local.post("/api/projects/import", json={"data": data}, headers=H(t["admin"])).status_code == 200


def test_demo_is_unaffected(tmp_path, monkeypatch, client):
    monkeypatch.setenv("CANON_DEMO", "1")
    monkeypatch.setenv("CANON_AUTH", "1")  # even if someone sets it, the demo never asks for a token
    assert client.get("/api/collab/status").json()["auth_enabled"] is False
    assert client.get("/api/projects").status_code == 200
    assert client.post("/api/collab/comments", json={"entity": "thinker", "entity_id": 1, "body": "x"}).status_code == 403  # read-only demo
    assert client.get("/api/share/gallery").status_code == 200


def test_seed_demo_and_static_paths(client):
    from canon import db as dbmod
    from canon.features import collab
    from canon.features.projects import ensure_default_project

    client.post("/api/ingest/sample")
    with dbmod.SessionLocal() as s:
        pid = ensure_default_project(s).id
        collab.seed_demo(s, pid)
        s.commit()
        paths = collab.static_paths(s, pid)
    tid = client.get("/api/thinkers").json()[0]["id"]
    assert [c["author"] for c in client.get("/api/collab/comments", params={"entity": "thinker", "entity_id": tid}).json()][0].endswith("(example)")
    pub = client.get(f"/api/share/{collab.DEMO_TOKEN}").json()
    assert pub["kind"] == "universe" and pub["snapshot"]["persons"] and pub["snapshot"]["thinker"]["name"].startswith("Thornfield")
    assert client.get("/api/share/gallery").json()[0]["token"] == collab.DEMO_TOKEN
    for p in paths:
        assert client.get("/api" + p).status_code == 200, p
    assert f"/share/{collab.DEMO_TOKEN}" in paths and f"/collab/comments?entity=thinker&entity_id={tid}" in paths


# ---------------------------------------------------------------- review fixes

def test_html_export_data_is_valid_json_with_comment_markers(client):
    snap = {"note": "a <!-- b </script> c <script>"}
    page = client.post("/api/collab/html", json={"title": "T", "kind": "view", "snapshot": snap}).text
    raw = page.split('<script id="data" type="application/json">')[1].split("</script>")[0]
    assert "<" not in raw
    assert json.loads(raw)["snapshot"] == snap  # the page's JSON.parse would fail on an invalid escape such as \!


def test_sync_receive_of_a_new_project_is_admin_only(local):
    t = setup_team(local)
    data = local.get(f"/api/projects/{t['pid']}/export", headers=H(t["admin"], t["pid"])).json()
    data["sync_uid"] = "f" * 32
    assert local.post("/api/sync/receive", json={"data": data}, headers=H(t["editor"])).status_code == 403
    r = local.post("/api/sync/receive", json={"data": data}, headers=H(t["admin"]))
    assert r.status_code == 200 and r.json()["created"] is True


def test_saved_view_routes_are_in_app_links_only(client):
    v = client.post("/api/views", json={"name": "x", "route": "javascript:alert(document.cookie)"}).json()
    assert v["route"] == "#/"
    assert client.post("/api/views", json={"name": "ok", "route": "#/thinker/1/universe"}).json()["route"] == "#/thinker/1/universe"
    pid = client.get("/api/projects/current").json()["id"]
    data = client.get(f"/api/projects/{pid}/export", params={"corpus": False}).json()
    data["views"].append({"name": "evil", "route": "javascript:alert(1)"})
    new = client.post("/api/projects/import", json={"data": data}).json()["project"]
    routes = [x["route"] for x in client.get("/api/views", headers={"X-Canon-Project": str(new["id"])}).json()]
    assert routes and all(r.startswith("#/") for r in routes)


def test_comment_dates_survive_export_import(client):
    client.post("/api/ingest/sample")
    tid = client.get("/api/thinkers").json()[0]["id"]
    client.post("/api/collab/comments", json={"entity": "thinker", "entity_id": tid, "body": "Old"})
    pid = client.get("/api/projects/current").json()["id"]
    data = client.get(f"/api/projects/{pid}/export", params={"corpus": False}).json()
    data["features"]["collab"]["comments"][0]["created_at"] = "2020-01-02T03:04:05"
    new = client.post("/api/projects/import", json={"data": data}).json()["project"]
    got = client.get("/api/collab/comments", headers={"X-Canon-Project": str(new["id"])}).json()
    assert got[0]["created_at"].startswith("2020-01-02T03:04:05")


def test_creating_a_project_claims_only_that_project(local):
    t = setup_team(local)
    assert local.post("/api/collab/disable", headers=H(t["admin"])).json()["mode"] == "single"
    loose = local.post("/api/projects", json={"name": "Made while single-user"}).json()["id"]
    from canon.integrations import config
    config.save({"CANON_AUTH": "1"})
    mine = local.post("/api/projects", json={"name": "Editor's"}, headers=H(t["editor"])).json()["id"]
    assert local.get("/api/collab/me", headers=H(t["editor"], mine)).json()["role"] == "owner"
    assert local.get("/api/collab/me", headers=H(t["editor"], loose)).json()["role"] is None
    assert local.get(f"/api/projects/{loose}", headers=H(t["editor"])).status_code == 403
    assert local.get(f"/api/projects/{loose}", headers=H(t["admin"])).status_code == 200
