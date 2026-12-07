"""Memo API: CRUD with versions, generators, exports."""
from __future__ import annotations

import difflib
import re
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ...deps import get_db
from ...integrations import IntegrationError, NotConfigured, Offline
from ...models import CitationEvent, CitedWork, Person, Thinker, Work
from ..projects import Project, current_project, require_thinker, thinker_ids
from . import exporting, generators, refs
from .models import ENTITIES, KINDS, Memo, MemoAttachment, MemoVersion, now
from .styles import STYLES, Formatter

router = APIRouter(prefix="/api", tags=["memos"])


# ---------------------------------------------------------------- shaping

def get_memo(db: Session, project: Project, mid: int) -> Memo:
    m = db.get(Memo, mid)
    if not m or m.project_id != project.id:
        raise HTTPException(404, "memo not found")
    return m


def pair_ref(a: int, b: int) -> str:
    return f"{min(a, b)}-{max(a, b)}"


def attachment_out(db: Session, a: MemoAttachment) -> dict:
    label, route = f"{a.entity} {a.ref}", None
    try:
        i = int(a.ref) if a.ref.isdigit() else 0
        if a.entity == "thinker":
            t = db.get(Thinker, i)
            label, route = (t.name if t else label), f"#/thinker/{i}/memos"
        elif a.entity == "person":
            p = db.get(Person, i)
            label = p.name if p else label
        elif a.entity == "work":
            w = db.get(Work, i)
            label = f"{w.title} ({w.year})" if w else label
        elif a.entity == "citation":
            cw = db.get(CitedWork, i)
            p = db.get(Person, cw.person_id) if cw else None
            label = f"{p.name if p else '?'}: {cw.title or 'untitled'} ({cw.year})" if cw else label
        elif a.entity == "event":
            e = db.get(CitationEvent, i)
            w = db.get(Work, e.work_id) if e else None
            label = f"Citation in {w.title}, p. {e.page}" if e and w else label
        elif a.entity == "hypothesis":
            from ..hypotheses.models import Hypothesis

            h = db.get(Hypothesis, i)
            label, route = (h.title if h else label), "#/hypotheses/%d" % i
        elif a.entity == "school":
            from ..schools.models import School  # type: ignore

            s = db.get(School, i)
            label = s.name if s else label
        elif a.entity == "pair":
            x, _, y = a.ref.partition("-")
            ta, tb = db.get(Thinker, int(x)), db.get(Thinker, int(y))
            label = f"{ta.name} and {tb.name}" if ta and tb else label
    except Exception:
        pass
    return {"entity": a.entity, "id": a.ref, "label": label, "route": route}


def version_count(db: Session, mid: int) -> int:
    return db.scalar(select(func.count()).select_from(MemoVersion).where(MemoVersion.memo_id == mid)) or 0


def memo_brief(db: Session, m: Memo) -> dict:
    atts = db.scalars(select(MemoAttachment).where(MemoAttachment.memo_id == m.id).order_by(MemoAttachment.id)).all()
    plain = " ".join(re.sub(r"[#*_>`]+", " ", refs.TOKEN.sub("", m.body)).split())
    return {"id": m.id, "title": m.title, "kind": m.kind, "generator": m.generator, "pinned": m.pinned,
            "ai_generated": m.ai_generated, "ai_model": m.ai_model, "cost_usd": round(m.cost_usd, 5),
            "attachments": [attachment_out(db, a) for a in atts], "excerpt": plain[:200], "words": len(plain.split()),
            "versions": version_count(db, m.id), "created_at": m.created_at.isoformat(), "updated_at": m.updated_at.isoformat()}


def memo_detail(db: Session, m: Memo) -> dict:
    recs = refs.records_for(db, m.body)
    fmt = Formatter(list(recs.values()), "chicago")
    return {**memo_brief(db, m), "body": m.body,
            "refs": {f"{k}{i}": {"label": fmt.label(r), "entry": fmt.entry(r)} for (k, i), r in recs.items()}}


def snapshot(db: Session, m: Memo, source: str, *, method: str = "", note: str = "") -> MemoVersion:
    n = (db.scalar(select(func.max(MemoVersion.n)).where(MemoVersion.memo_id == m.id)) or 0) + 1
    v = MemoVersion(memo_id=m.id, n=n, title=m.title, body=m.body, source=source, method=method,
                    ai_generated=m.ai_generated, ai_model=m.ai_model, cost_usd=m.cost_usd, note=note)
    db.add(v)
    return v


def set_attachments(db: Session, project: Project, m: Memo, atts: list[dict]) -> None:
    tids = thinker_ids(db, project.id)
    db.execute(delete(MemoAttachment).where(MemoAttachment.memo_id == m.id))
    seen = set()
    for a in atts:
        ent, ref = str(a.get("entity")), str(a.get("id"))
        if ent not in ENTITIES:
            raise HTTPException(400, f"attachment type must be one of {', '.join(ENTITIES)}")
        if ent == "pair":
            x, _, y = ref.partition("-")
            if not (x.isdigit() and y.isdigit() and int(x) in tids and int(y) in tids):
                raise HTTPException(400, "a pair attachment needs two thinkers of this project")
            ref = pair_ref(int(x), int(y))
        elif not ref.isdigit():
            raise HTTPException(400, "attachment id must be a number")
        if ent == "thinker" and int(ref) not in tids:
            raise HTTPException(404, "thinker not found in this project")
        if (ent, ref) not in seen:
            seen.add((ent, ref))
            db.add(MemoAttachment(memo_id=m.id, entity=ent, ref=ref))


def _check_kind(kind: str):
    if kind not in KINDS:
        raise HTTPException(400, f"kind must be one of {', '.join(KINDS)}")


# ---------------------------------------------------------------- static routes first

@router.get("/memos/export-options")
def export_options():
    return {"styles": [{"key": k, "label": v} for k, v in STYLES.items()],
            "formats": ["markdown", "latex", "bibtex"], "zotero": exporting.zotero_configured()}


class AttIn(BaseModel):
    entity: str
    id: int | str


class MemoIn(BaseModel):
    title: str
    body: str = ""
    kind: str = "memo"
    attachments: list[AttIn] = []
    pinned: bool = False


@router.get("/memos")
def list_memos(project: Project = Depends(current_project), db: Session = Depends(get_db)):
    ms = db.scalars(select(Memo).where(Memo.project_id == project.id)
                    .order_by(Memo.pinned.desc(), Memo.updated_at.desc(), Memo.id.desc())).all()
    return [memo_brief(db, m) for m in ms]


@router.post("/memos")
def create_memo(body: MemoIn, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    if not body.title.strip():
        raise HTTPException(400, "a memo needs a title")
    _check_kind(body.kind)
    m = Memo(project_id=project.id, title=body.title.strip()[:300], body=body.body, kind=body.kind, pinned=body.pinned)
    db.add(m)
    db.flush()
    set_attachments(db, project, m, [a.model_dump() for a in body.attachments])
    snapshot(db, m, "created")
    db.commit()
    return memo_detail(db, m)


# ---------------------------------------------------------------- generators

class AuthorIn(BaseModel):
    thinker_id: int
    use_ai: bool = True


class PairIn(BaseModel):
    a: int
    b: int
    use_ai: bool = True


class OutlineIn(BaseModel):
    title: str = ""
    hypothesis_id: Optional[int] = None
    event_ids: list[int] = []
    passages: list[dict] = []  # {work_id, page, excerpt?}
    include_stances: list[str] = ["support", "weaken", "contradict"]
    use_ai: bool = True


class AskIn(BaseModel):
    thinker_id: int
    question: str
    save: bool = False


def _find(db: Session, project: Project, generator: str, entity: str, ref: str) -> Memo | None:
    return db.scalar(select(Memo).join(MemoAttachment, MemoAttachment.memo_id == Memo.id)
                     .where(Memo.project_id == project.id, Memo.generator == generator,
                            MemoAttachment.entity == entity, MemoAttachment.ref == ref).order_by(Memo.id).limit(1))


def store_generated(db: Session, project: Project, memo: Memo | None, *, title: str, body: str, kind: str,
                    generator: str, atts: list[dict], res) -> Memo:
    llm = res is not None and res.method == "llm"
    if memo is None:
        memo = Memo(project_id=project.id, title=title, kind=kind, generator=generator)
        db.add(memo)
        db.flush()
        set_attachments(db, project, memo, atts)
    memo.body, memo.title = body, title
    memo.ai_generated, memo.ai_model = llm, (res.model if llm else None)
    memo.cost_usd = res.cost_usd if res else 0.0
    memo.updated_at = now()
    snapshot(db, memo, "generated", method="llm" if llm else "heuristic",
             note=(res.note if res and res.note else "")[:300])
    db.commit()
    return memo


def _generated_out(db: Session, memo: Memo, res) -> dict:
    return {**memo_detail(db, memo), "ai": res.as_dict() if res else None}


@router.post("/memos/generate/author-analysis")
def gen_author(body: AuthorIn, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    t = require_thinker(db, project, body.thinker_id)
    f = generators.thinker_facts(db, t)
    draft = generators.author_analysis_draft(db, project, t, f)
    text, res = draft, None
    if body.use_ai:
        text, res = generators.write_up(db, "memos.author_analysis", draft,
                                        f"Write an analytical essay (about 500-700 words) on whom {t.name} cites and how their citing changes over time.")
    memo = store_generated(db, project, _find(db, project, "author_analysis", "thinker", str(t.id)),
                           title=f"Author analysis: {t.name}", body=text, kind="essay", generator="author_analysis",
                           atts=[{"entity": "thinker", "id": t.id}], res=res)
    return _generated_out(db, memo, res)


@router.post("/memos/generate/pair")
def gen_pair(body: PairIn, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    if body.a == body.b:
        raise HTTPException(400, "choose two different thinkers")
    a, b = require_thinker(db, project, body.a), require_thinker(db, project, body.b)
    if a.id > b.id:
        a, b = b, a
    draft = generators.pair_memo_draft(db, a, b)
    text, res = draft, None
    if body.use_ai:
        text, res = generators.write_up(db, "memos.pair_memo", draft,
                                        f"Write a short comparative memo (about 400 words) on what {a.name} and {b.name} share and where they differ in whom they cite.")
    memo = store_generated(db, project, _find(db, project, "pair_memo", "pair", pair_ref(a.id, b.id)),
                           title=f"Pair memo: {a.name} and {b.name}", body=text, kind="analysis", generator="pair_memo",
                           atts=[{"entity": "pair", "id": pair_ref(a.id, b.id)}, {"entity": "thinker", "id": a.id},
                                 {"entity": "thinker", "id": b.id}], res=res)
    return _generated_out(db, memo, res)


@router.post("/memos/generate/outline")
def gen_outline(body: OutlineIn, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    from ..hypotheses.models import EvidenceLink, Hypothesis
    from ..hypotheses.routes import evidence_out, get_hyp

    items: list[dict] = []
    claim, title, atts = "", body.title.strip(), []
    tids = thinker_ids(db, project.id)
    if body.hypothesis_id:
        h = get_hyp(db, project, body.hypothesis_id)
        claim, title = h.statement or h.title, title or h.title
        atts = [{"entity": "hypothesis", "id": h.id}]
        for e in db.scalars(select(EvidenceLink).where(EvidenceLink.hypothesis_id == h.id).order_by(EvidenceLink.id)):
            if e.stance not in body.include_stances:
                continue
            d = evidence_out(db, e)
            if d["target_type"] == "memo":
                items.append({"stance": d["stance"], "label": d["label"], "note": d["note"]})
                continue
            items.append({"stance": d["stance"], "work_id": d["work_id"], "page": d["page"],
                          "page_label": d["printed_page"] or d["page"], "excerpt": d["excerpt"],
                          "label": d["label"] if d["target_type"] == "event" else "", "note": d["note"],
                          "cited_work_id": d.get("cited_work_id")})
    for eid in body.event_ids:
        e = db.get(CitationEvent, eid)
        w = db.get(Work, e.work_id) if e else None
        if not w or w.thinker_id not in tids:
            raise HTTPException(404, f"citation event {eid} not found in this project")
        p = db.get(Person, e.person_id) if e.person_id else None
        items.append({"work_id": w.id, "page": e.page, "page_label": generators.page_label(db, w.id, e.page),
                      "excerpt": e.snippet or e.raw, "label": f"Cites {p.name}" if p else "Citation",
                      "cited_work_id": e.cited_work_id, "group": f"{w.title} ({w.year})"})
        atts.append({"entity": "event", "id": e.id})
    for ps in body.passages:
        w = db.get(Work, int(ps.get("work_id") or 0))
        if not w or w.thinker_id not in tids:
            raise HTTPException(404, "passage text not found in this project")
        pg = int(ps.get("page") or 1)
        items.append({"work_id": w.id, "page": pg, "page_label": generators.page_label(db, w.id, pg),
                      "excerpt": ps.get("excerpt", ""), "group": f"{w.title} ({w.year})"})
    if not items and not claim:
        raise HTTPException(400, "choose a hypothesis, citation events or passages to outline")
    draft = generators.outline_draft(db, title or "Selected evidence", items, claim)
    text, res = draft, None
    if body.use_ai:
        text, res = generators.write_up(db, "memos.outline", draft,
                                        "Turn this evidence into a numbered argument outline (nested numbered list). Each point is a short sentence; keep one citation per supporting item.")
    memo = store_generated(db, project, None, title=f"Outline: {title or 'Selected evidence'}", body=text, kind="outline",
                           generator="outline", atts=atts, res=res)
    return _generated_out(db, memo, res)


@router.post("/memos/ask")
def ask(body: AskIn, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    t = require_thinker(db, project, body.thinker_id)
    if not body.question.strip():
        raise HTTPException(400, "ask a question")
    out = generators.ask_author(db, t, body.question.strip())
    db.commit()  # embeddings computed on the way
    if body.save:
        sources = "\n".join(f"{h['n']}. {h['token']} “{h['excerpt']}”" for h in out["sources"])
        text = f"# Question about {t.name}\n\n**Question:** {body.question.strip()}\n\n**Answer:** {out['answer']}\n\n## Passages\n\n{sources}\n"
        res = type("R", (), {"method": out["ai"]["method"], "model": out["ai"]["model"], "cost_usd": out["ai"]["cost_usd"],
                             "note": out["ai"]["note"]})()
        memo = store_generated(db, project, None, title=f"Q: {body.question.strip()[:80]}", body=text, kind="memo",
                               generator="ask", atts=[{"entity": "thinker", "id": t.id}], res=res)
        out["memo_id"] = memo.id
    return out


# ---------------------------------------------------------------- one memo

class MemoPatch(BaseModel):
    title: Optional[str] = None
    body: Optional[str] = None
    kind: Optional[str] = None
    pinned: Optional[bool] = None
    attachments: Optional[list[AttIn]] = None
    note: str = ""


@router.get("/memos/{mid}")
def read_memo(mid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    return memo_detail(db, get_memo(db, project, mid))


@router.patch("/memos/{mid}")
def patch_memo(mid: int, body: MemoPatch, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    m = get_memo(db, project, mid)
    changed = False
    if body.title is not None and body.title.strip() != m.title:
        if not body.title.strip():
            raise HTTPException(400, "a memo needs a title")
        m.title, changed = body.title.strip()[:300], True
    if body.body is not None and body.body != m.body:
        m.body, changed = body.body, True
        m.ai_generated, m.ai_model, m.cost_usd = False, None, 0.0  # the text is now the researcher's own edit
    if body.kind is not None:
        _check_kind(body.kind)
        m.kind = body.kind
    if body.pinned is not None:
        m.pinned = body.pinned
    if body.attachments is not None:
        set_attachments(db, project, m, [a.model_dump() for a in body.attachments])
    if changed:
        snapshot(db, m, "edit", note=body.note)
    m.updated_at = now()
    db.commit()
    return memo_detail(db, m)


@router.delete("/memos/{mid}")
def delete_memo(mid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    from ..hypotheses.models import EvidenceLink

    m = get_memo(db, project, mid)
    db.execute(delete(EvidenceLink).where(EvidenceLink.target_type == "memo", EvidenceLink.target_id == m.id))
    db.delete(m)
    db.commit()
    return {"deleted": mid}


def _line_stats(old: str, new: str) -> tuple[int, int]:
    add = rem = 0
    for ln in difflib.ndiff(old.splitlines(), new.splitlines()):
        if ln.startswith("+ "):
            add += 1
        elif ln.startswith("- "):
            rem += 1
    return add, rem


@router.get("/memos/{mid}/versions")
def versions(mid: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    get_memo(db, project, mid)
    vs = db.scalars(select(MemoVersion).where(MemoVersion.memo_id == mid).order_by(MemoVersion.n)).all()
    out, prev = [], ""
    for v in vs:
        add, rem = _line_stats(prev, v.body)
        out.append({"n": v.n, "title": v.title, "source": v.source, "method": v.method, "ai_generated": v.ai_generated,
                    "ai_model": v.ai_model, "cost_usd": round(v.cost_usd, 5), "note": v.note, "added": add,
                    "removed": rem, "words": len(v.body.split()), "created_at": v.created_at.isoformat()})
        prev = v.body
    return out[::-1]


def _version(db: Session, mid: int, n: int) -> MemoVersion:
    v = db.scalar(select(MemoVersion).where(MemoVersion.memo_id == mid, MemoVersion.n == n))
    if not v:
        raise HTTPException(404, "version not found")
    return v


@router.get("/memos/{mid}/versions/{n}")
def read_version(mid: int, n: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    get_memo(db, project, mid)
    v = _version(db, mid, n)
    prev = db.scalar(select(MemoVersion).where(MemoVersion.memo_id == mid, MemoVersion.n == n - 1))
    diff = list(difflib.unified_diff((prev.body if prev else "").splitlines(), v.body.splitlines(), lineterm="", n=2))
    return {"n": v.n, "title": v.title, "body": v.body, "source": v.source, "method": v.method,
            "ai_generated": v.ai_generated, "ai_model": v.ai_model, "cost_usd": round(v.cost_usd, 5), "note": v.note,
            "created_at": v.created_at.isoformat(), "diff": diff[2:]}


@router.post("/memos/{mid}/versions/{n}/restore")
def restore_version(mid: int, n: int, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    m = get_memo(db, project, mid)
    v = _version(db, mid, n)
    m.title, m.body, m.ai_generated, m.ai_model, m.cost_usd = v.title, v.body, v.ai_generated, v.ai_model, v.cost_usd
    snapshot(db, m, "restore", method=v.method, note=f"Restored version {n}")
    m.updated_at = now()
    db.commit()
    return memo_detail(db, m)


# ---------------------------------------------------------------- exports

@router.get("/memos/{mid}/export")
def export_memo(mid: int, format: str = "markdown", style: str = "chicago", project: Project = Depends(current_project),
                db: Session = Depends(get_db)):
    return exporting.export_memo(db, get_memo(db, project, mid), format, style)


class ZoteroIn(BaseModel):
    collection: str


def _zotero(db: Session, body: str, collection: str) -> dict:
    try:
        return exporting.send_to_zotero(db, body, collection)
    except NotConfigured as e:
        raise HTTPException(400, str(e))
    except Offline as e:
        raise HTTPException(503, str(e))
    except IntegrationError as e:
        raise HTTPException(502, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.post("/memos/{mid}/zotero")
def memo_to_zotero(mid: int, body: ZoteroIn, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    return _zotero(db, get_memo(db, project, mid).body, body.collection)


@router.post("/hypotheses/{hid}/zotero")
def hypothesis_to_zotero(hid: int, body: ZoteroIn, project: Project = Depends(current_project), db: Session = Depends(get_db)):
    from ..hypotheses.routes import get_hyp

    return _zotero(db, exporting.hypothesis_markdown(db, get_hyp(db, project, hid)), body.collection)
