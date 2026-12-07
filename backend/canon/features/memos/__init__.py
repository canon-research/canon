"""Memos, analyses and writing support (DESIGN.md §3.10): markdown memos with versions, attachments to the things they
are about, generators (outline, author analysis, pair memo, ask about an author) and exports (Markdown, LaTeX, BibTeX,
Zotero) in Chicago, APA or MLA style."""
from __future__ import annotations

import re
from urllib.parse import quote, unquote
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...portable import Refs
from ..projects import thinker_ids
from .models import Memo, MemoAttachment, MemoVersion, new_uid
from .routes import pair_ref, router, set_attachments, snapshot  # noqa: F401
from . import generators
from .refs import TOKEN

ORDER = 110  # import after schools (100): attachments to schools are matched by name


def seed_demo(db: Session, project_id: int) -> None:
    from ...models import Thinker
    from ..projects import Project
    from .models import now

    if db.scalar(select(Memo.id).where(Memo.project_id == project_id).limit(1)):
        return
    project = db.get(Project, project_id)
    by = {t.name: t for t in db.scalars(select(Thinker).where(Thinker.id.in_(thinker_ids(db, project_id))))}
    ada, dan = by.get("Thornfield, Ada"), by.get("Okafor, Daniel")
    if not ada or not dan:
        return

    def add(title, body, kind, generator, atts, source="generated"):
        m = Memo(project_id=project_id, title=title, body=body, kind=kind, generator=generator, pinned=generator == "author_analysis")
        db.add(m)
        db.flush()
        set_attachments(db, project, m, atts)
        snapshot(db, m, source, method="heuristic" if generator else "")
        db.flush()
        return m

    add(f"Author analysis: {ada.name}", generators.author_analysis_draft(db, project, ada), "essay", "author_analysis",
        [{"entity": "thinker", "id": ada.id}])
    a, b = sorted((ada, dan), key=lambda t: t.id)
    add(f"Pair memo: {a.name} and {b.name}", generators.pair_memo_draft(db, a, b), "analysis", "pair_memo",
        [{"entity": "pair", "id": pair_ref(a.id, b.id)}, {"entity": "thinker", "id": a.id}, {"entity": "thinker", "id": b.id}])
    from ..hypotheses.models import EvidenceLink, Hypothesis
    from ..hypotheses.routes import evidence_out

    h = db.scalar(select(Hypothesis).where(Hypothesis.project_id == project_id).order_by(Hypothesis.id))
    if h:
        items = []
        for e in db.scalars(select(EvidenceLink).where(EvidenceLink.hypothesis_id == h.id).order_by(EvidenceLink.id)):
            d = evidence_out(db, e)
            items.append({"stance": d["stance"], "work_id": d["work_id"], "page": d["page"],
                          "page_label": d["printed_page"] or d["page"], "excerpt": d["excerpt"], "note": d["note"]})
        add(f"Outline: {h.title}", generators.outline_draft(db, h.title, items, h.statement), "outline", "outline",
            [{"entity": "hypothesis", "id": h.id}])
    db.flush()


def static_paths(db: Session, project_id: int) -> list[str]:
    paths = ["/memos", "/memos/export-options"]
    for m in db.scalars(select(Memo).where(Memo.project_id == project_id)):
        paths += [f"/memos/{m.id}", f"/memos/{m.id}/versions", f"/memos/{m.id}/versions/1"]
        paths += [f"/memos/{m.id}/export?format={f}&style=chicago" for f in ("markdown", "latex", "bibtex")]
    return paths


# ---------------------------------------------------------------- export / import (tokens made portable)

_PORT = re.compile(r"\[@([wc])([^\s,\]]+)")


def _to_portable(db: Session, text: str) -> str:
    refs = Refs(db)

    def sub(m):
        i = int(m.group(2)) if m.group(2).isdigit() else 0
        key = refs.work(i) if m.group(1) == "w" else refs.cited_work(i)
        return f"[@{m.group(1)}{quote(key or 'unknown', safe='')}"

    return _PORT.sub(sub, text or "")


def _from_portable(db: Session, text: str, ctx) -> str:
    def sub(m):
        ref = unquote(m.group(2))
        i = ctx.work(ref) if m.group(1) == "w" else ctx.cited_work(ref)
        return f"[@{m.group(1)}{i}" if i else "[@x0"

    return _PORT.sub(sub, text or "").replace("[@x0", "[@w0")


def export_project(db: Session, project_id: int) -> dict:
    refs = Refs(db)
    from ...models import CitedWork  # noqa: F401
    from ..hypotheses.models import EvidenceLink, Hypothesis

    out, links = [], []
    for m in db.scalars(select(Memo).where(Memo.project_id == project_id).order_by(Memo.id)):
        atts = []
        for a in db.scalars(select(MemoAttachment).where(MemoAttachment.memo_id == m.id)):
            ref: object = a.ref
            i = int(a.ref) if a.ref.isdigit() else 0
            if a.entity == "thinker":
                ref = refs.thinker(i)
            elif a.entity == "pair":
                x, _, y = a.ref.partition("-")
                ref = [refs.thinker(int(x)), refs.thinker(int(y))]
            elif a.entity == "person":
                ref = refs.person(i)
            elif a.entity == "work":
                ref = refs.work(i)
            elif a.entity == "citation":
                ref = refs.cited_work(i)
            elif a.entity == "event":
                ref = refs.event(i)
            elif a.entity == "hypothesis":
                h = db.get(Hypothesis, i)
                ref = h.uid if h else None
            elif a.entity == "school":
                try:
                    from ..schools.models import School  # type: ignore

                    s = db.get(School, i)
                    ref = s.name if s else None
                except Exception:
                    ref = None
            if ref:
                atts.append({"entity": a.entity, "ref": ref})
        vers = [{"n": v.n, "title": v.title, "body": _to_portable(db, v.body), "source": v.source, "method": v.method,
                 "ai_generated": v.ai_generated, "ai_model": v.ai_model, "cost_usd": v.cost_usd, "note": v.note,
                 "created_at": v.created_at.isoformat()}
                for v in db.scalars(select(MemoVersion).where(MemoVersion.memo_id == m.id).order_by(MemoVersion.n))]
        out.append({"uid": m.uid, "title": m.title, "body": _to_portable(db, m.body), "kind": m.kind,
                    "generator": m.generator, "ai_generated": m.ai_generated, "ai_model": m.ai_model,
                    "cost_usd": m.cost_usd, "pinned": m.pinned, "created_at": m.created_at.isoformat(),
                    "attachments": atts, "versions": vers})
        for e in db.scalars(select(EvidenceLink).where(EvidenceLink.target_type == "memo", EvidenceLink.target_id == m.id)):
            h = db.get(Hypothesis, e.hypothesis_id)
            if h and h.project_id == project_id:
                links.append({"hypothesis": h.uid, "memo": m.uid, "stance": e.stance, "note": e.note,
                              "added_by": e.added_by})
    return {"memos": out, "evidence_links": links}


def import_project(db: Session, project_id: int, data: dict, ctx) -> None:
    from ..hypotheses.models import EvidenceLink, Hypothesis

    def when(s):
        try:
            return datetime.fromisoformat(s)
        except (TypeError, ValueError):
            return None

    hyps = {h.uid: h.id for h in db.scalars(select(Hypothesis).where(Hypothesis.project_id == project_id))}
    memo_ids: dict[str, int] = {}
    for md in data.get("memos", []):
        m = Memo(project_id=project_id, uid=md.get("uid") or new_uid(), title=md["title"],
                 body=_from_portable(db, md.get("body", ""), ctx), kind=md.get("kind", "memo"),
                 generator=md.get("generator", ""), ai_generated=bool(md.get("ai_generated")), ai_model=md.get("ai_model"),
                 cost_usd=md.get("cost_usd", 0.0), pinned=bool(md.get("pinned")))
        if when(md.get("created_at")):
            m.created_at = when(md["created_at"])
        db.add(m)
        db.flush()
        memo_ids[m.uid] = m.id
        for a in md.get("attachments", []):
            ent, ref, rid = a["entity"], a["ref"], None
            if ent == "thinker":
                rid = ctx.thinker(ref)
            elif ent == "pair":
                x, y = ctx.thinker(ref[0]), ctx.thinker(ref[1])
                rid = pair_ref(x, y) if x and y else None
            elif ent == "person":
                rid = ctx.person(ref)
            elif ent == "work":
                rid = ctx.work(ref)
            elif ent == "citation":
                rid = ctx.cited_work(ref)
            elif ent == "event":
                rid = ctx.event(ref)
            elif ent == "hypothesis":
                rid = hyps.get(ref)
            elif ent == "school":
                try:
                    from ..schools.models import School  # type: ignore

                    rid = db.scalar(select(School.id).where(School.project_id == project_id, School.name == ref))
                except Exception:
                    rid = None
            if rid:
                db.add(MemoAttachment(memo_id=m.id, entity=ent, ref=str(rid)))
            else:
                ctx.warnings.append(f"Memo “{m.title}”: an attachment ({ent}) could not be matched and was dropped")
        for v in md.get("versions", []):
            db.add(MemoVersion(memo_id=m.id, n=v["n"], title=v["title"], body=_from_portable(db, v.get("body", ""), ctx),
                               source=v.get("source", "edit"), method=v.get("method", ""),
                               ai_generated=bool(v.get("ai_generated")), ai_model=v.get("ai_model"),
                               cost_usd=v.get("cost_usd", 0.0), note=v.get("note", ""),
                               created_at=when(v.get("created_at")) or m.created_at))
    for l in data.get("evidence_links", []):
        if l.get("hypothesis") in hyps and l.get("memo") in memo_ids:
            db.add(EvidenceLink(hypothesis_id=hyps[l["hypothesis"]], target_type="memo", target_id=memo_ids[l["memo"]],
                                stance=l["stance"], note=l.get("note", ""), added_by=l.get("added_by", "human")))
