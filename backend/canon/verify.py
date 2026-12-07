"""Optional LLM pass over rule-based extraction: check doubtful events and look for missed citations."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from .llm import get_provider, parse_json
from .models import AIRun, CitationEvent, Person, TextChunk, Work
from .names import parse_name
from .store import Resolver, resolve_work

VERIFY_SYSTEM = (
    "You check citation extraction from scholarly texts. You are given a page of text and the citations a "
    "rule-based extractor found on it. Reply with JSON only."
)

VERIFY_PROMPT = """Page {page} of "{title}" ({year}).

<page>
{text}
</page>

Citations found on this page (id, person, form, raw match):
{found}

1. For each listed id, say whether it is a real citation of that person (not a false positive such as a place, a book title read as a name, or a common word).
2. List citations of persons on this page that the list misses, including allusions where the person is not named but clearly meant.

Reply with JSON: {{"checks": [{{"id": 12, "valid": true, "person": "Surname, Given"}}],
 "missed": [{{"person": "Surname, Given", "year": 1944, "title": null, "form": "explicit|parenthetical|not_named", "quote": "short exact quote from the page"}}]}}"""


def verify_work(db: Session, w: Work, threshold: float = 0.75) -> dict:
    prov = get_provider()
    calls, cost, added = 0, 0.0, 0
    res = Resolver(db)
    chunks = db.scalars(select(TextChunk).where(TextChunk.work_id == w.id).order_by(TextChunk.page)).all()
    for c in chunks:
        evs = db.scalars(select(CitationEvent).where(CitationEvent.work_id == w.id, CitationEvent.page == c.page)).all()
        names = {e.person_id: db.get(Person, e.person_id).name for e in evs if e.person_id}
        found = "\n".join(f"- {e.id} | {names.get(e.person_id, '?')} | {e.form} | {e.raw[:120]}" for e in evs) or "(none)"
        out = prov.complete(VERIFY_SYSTEM, VERIFY_PROMPT.format(page=c.printed_page or c.page, title=w.title,
                                                                 year=w.year or "n.d.", text=c.text, found=found))
        calls += 1
        cost += out.cost_usd
        db.add(AIRun(provider=prov.name, model=out.model, purpose="verify_extraction", input_tokens=out.input_tokens,
                     output_tokens=out.output_tokens, cost_usd=out.cost_usd, work_id=w.id))
        try:
            data = parse_json(out.text)
        except Exception:
            continue
        by_id = {e.id: e for e in evs}
        for chk in data.get("checks", []):
            e = by_id.get(chk.get("id"))
            if not e or e.status != "auto":
                continue
            if chk.get("valid") is False and e.confidence < threshold:
                e.confidence = round(min(e.confidence, 0.3), 2)
            elif chk.get("valid"):
                e.confidence = round(max(e.confidence, 0.9), 2)
        for m in data.get("missed", [])[:20]:
            p = parse_name(m.get("person") or "")
            if not p:
                continue
            person = res.get_or_create(*p)
            cw = resolve_work(db, person, m.get("title"), m.get("year") if isinstance(m.get("year"), int) else None)
            quote = (m.get("quote") or "")[:400]
            form = m.get("form") if m.get("form") in ("explicit", "parenthetical", "not_named") else "explicit"
            db.add(CitationEvent(work_id=w.id, person_id=person.id, cited_work_id=cw.id if cw else None, page=c.page,
                                 location="in_text", form=form, raw=quote or person.name, snippet=quote,
                                 confidence=0.6, method="llm"))
            added += 1
    db.flush()
    return {"llm_calls": calls, "cost_usd": round(cost, 4), "added": added}
