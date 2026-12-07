"""Top concepts (tf-idf over noun-ish terms) and the rule-based Defines / Criticizes / Builds on / Answers relations."""
from __future__ import annotations

import re
from collections import Counter

from sqlalchemy.orm import Session

from ..projects import Project
from . import index
from .textutil import doc_terms, name_words, sentences, tfidf_terms


def top_concepts(db: Session, project: Project, thinker_id: int | None = None, top: int = 20) -> dict:
    rows = index.passage_rows(db, project)
    texts = [r["text"] for r in rows]
    names = name_words(texts)
    docs = [doc_terms(t, names) for t in texts]
    scope = [i for i, r in enumerate(rows) if thinker_id is None or r["thinker_id"] == thinker_id]
    terms = tfidf_terms(docs, scope, top=top, min_df=2, min_count=3)
    for t in terms:
        who = Counter(rows[i]["thinker"] for i in scope if t["term"] in docs[i])
        t["thinkers"] = [{"name": n, "n": c} for n, c in who.most_common(4)]
        t["works"] = len({rows[i]["work_id"] for i in scope if t["term"] in docs[i]})
    return {"thinker_id": thinker_id, "scope": {"passages": len(scope), "of": len(rows)}, "concepts": terms}


# ---------------------------------------------------------------- relations

QUOTED = re.compile(r"[\"“‘']([^\"”’']{3,60})[\"”’']")

PRON = {"the", "a", "an", "it", "this", "that", "they", "he", "she", "these", "those", "but it", "which", "what", "who", "there"}
PERSON = re.compile(r"\b([A-Z][\w'-]+(?:\s+(?:de|von|van|of)\s+[A-Z][\w'-]+|\s+[A-Z][\w'-]+){0,2})(?:['’]s)?")
VIEW = r"(?:view|claim|argument|account|reading|idea|notion|position|premise|assumption|story)s?"

RELATIONS: dict[str, list[tuple[str, re.Pattern]]] = {
    "defines": [
        ("by X I mean", re.compile(r"\bby\s+(?:the\s+(?:term\s+)?)?[\"“]?([\w -]{3,50}?)[\"”]?,?\s+I\s+mean", re.I)),
        ("I call this", re.compile(r"\bI\s+(?:will\s+|shall\s+|propose\s+to\s+)?call\s+(?:this|that|it|these|those|such)\b\s*[\"“]?([\w -]{0,50})", re.I)),
        ("what I term", re.compile(r"\b(?:what|which)\s+I\s+(?:will\s+|shall\s+)?(?:term|call|name)\s+[\"“]?([\w -]{3,50})", re.I)),
        ("I use the term", re.compile(r"\bI\s+(?:use|introduce|coin|propose)\s+the\s+(?:term|word|notion|concept)\s+[\"“]?([\w -]{3,50})", re.I)),
        ("the concept of", re.compile(r"\bthe\s+(?:concept|notion|idea)\s+of\s+[\"“]?([\w -]{3,50})", re.I)),
        ("defined as", re.compile(r"\b([\w -]{3,50}?)\s+(?:is|are|will be|can be)\s+(?:best\s+)?defined\s+as\b", re.I)),
        ("I define", re.compile(r"\bI\s+define\s+[\"“]?([\w -]{3,50})", re.I)),
        ("I take X to be", re.compile(r"\bI\s+take\s+([\w -]{3,40}?)\s+to\s+(?:be|mean)\b", re.I)),
    ],
    "criticizes": [
        ("against X", re.compile(r"\b(?i:against)\s+(?:the\s+|this\s+|that\s+|such\s+a\s+)?" + "(?:" + VIEW + r")?\s*(?:of\s+|that\s+)?" + PERSON.pattern)),
        ("against this view", re.compile(r"\b(?i:against)\s+(?:this|that|such\s+a|the)\s+" + VIEW + r"\b", re.I)),
        ("X is wrong", re.compile(r"\b([\w' -]{3,60}?)\s+(?:is|are|was|were)\s+(?:simply\s+|quite\s+|largely\s+)?(?:wrong|mistaken|misleading|untenable)\b", re.I)),
        ("fails to", re.compile(r"\b([\w'’ -]{3,60}?)\s+(?:fails?|failed)\s+to\b", re.I)),
        ("criticize", re.compile(r"\bcriticis?(?:e|es|ed|ing|m)\b\s*(?:of\s+)?(?:the\s+)?([\w' -]{0,50})", re.I)),
        ("I reject", re.compile(r"\bI\s+(?:reject|dispute|deny|doubt)\s+(?:the\s+)?([\w' -]{0,50})", re.I)),
        ("overlooks", re.compile(r"\b(?:overlooks?|neglects?|ignores?|cannot\s+explain|leaves\s+out)\s+([\w' -]{0,50})", re.I)),
    ],
    "builds_on": [
        ("building on X", re.compile(r"\b(?i:build(?:ing|s)?\s+on)\s+(?:the\s+(?:work|account|argument)\s+of\s+)?" + PERSON.pattern)),
        ("builds on this", re.compile(r"\bI\s+build\s+on\b|\b(?:this|my)\s+(?:article|essay|chapter|book|study|argument)\s+builds\s+on\b", re.I)),
        ("following X", re.compile(r"\b(?i:following)\s+" + PERSON.pattern)),
        ("extends X", re.compile(r"\b(?:I|we|this\s+\w+)\s+(?:extend|develop|elaborate|take\s+up)s?\s+(?:the\s+)?(?:work|argument|account|idea|insight)?\s*(?:of\s+)?" + PERSON.pattern)),
        ("draws on", re.compile(r"\b(?:draw|draws|drawing)\s+on\s+(?:the\s+(?:work|account|argument)\s+of\s+)?" + PERSON.pattern)),
        ("starting point", re.compile(r"\btake\s+(?:this|that|it|" + PERSON.pattern + r")[\w' ,]{0,30}?\s+(?:as|for)\s+(?:the\s+|my\s+)?starting\s+point", re.I)),
    ],
    "answers": [
        ("in reply to X", re.compile(r"\b(?i:in\s+(?:reply|answer|response)\s+to)\s+(?:the\s+)?(?:" + PERSON.pattern + r"|([\w' -]{0,50}))")),
        ("responding to X", re.compile(r"\b(?i:respond(?:ing|s|ed)?\s+to)\s+(?:the\s+)?(?:" + PERSON.pattern + r"|([\w' -]{0,50}))")),
        ("answer the objection", re.compile(r"\b(?:I|we)\s+(?:answer|reply\s+to|address)\s+(?:the\s+)?(?:objection|challenge|charge|critique|criticism|question)s?\s*(?:of\s+|from\s+|posed\s+by\s+|that\s+)?([\w' -]{0,50})", re.I)),
        ("my answer", re.compile(r"\bmy\s+(?:answer|reply|response)\s+(?:to\s+)?([\w' -]{0,50})", re.I)),
    ],
}
LABELS = {"defines": "Defines", "criticizes": "Criticizes", "builds_on": "Builds on", "answers": "Answers"}
TRAIL = re.compile(r"\b(?:as|is|are|was|were|and|but|which|that|because|in|of|to|for|with|I|we|the|a|an|by|from|at|when)\s*$", re.I)
LEAD = re.compile(r"^(?:but|and|yet|however|so|thus|while|although|whereas|while|that|the|this)\s+", re.I)


def _clean(s: str | None) -> str:
    s = (s or "").strip(" ,;:.-\"“”'’")
    s = re.split(r"[,;:(]|\s(?:as|is|are|was|were|which|that|because|but|and|when|where|I)\s", s)[0]
    s = LEAD.sub("", s)
    for _ in range(3):
        s = TRAIL.sub("", s).strip()
    return s[:60]


def person_in(sentence: str) -> str:
    """The first proper name that is not the first word of the sentence."""
    for m in PERSON.finditer(sentence):
        if m.start() > 0:
            return m.group(1).strip()
    return ""


def _target(rel: str, sentence: str, groups: tuple) -> str:
    c = ""
    for g in groups:
        if g and len(_clean(g)) >= 3:
            c = _clean(g)
            break
    if rel == "defines":
        q = QUOTED.search(sentence)
        return q.group(1).strip() if q else ("" if c.lower() in PRON else c)
    if not c or c.lower() in PRON:
        return person_in(sentence) or (c if c.lower() not in PRON else "")
    return c


def classify_sentence(sentence: str) -> list[dict]:
    out = []
    for rel, pats in RELATIONS.items():
        for cue, pat in pats:
            m = pat.search(sentence)
            if m:
                out.append({"relation": rel, "cue": cue, "target": _target(rel, sentence, m.groups())})
                break
    return out


def relations(db: Session, project: Project, thinker_id: int) -> dict:
    """Rule-based extraction from the thinker's own passages (not their quotations of others, not notes)."""
    rows = [r for r in index.passage_rows(db, project, [thinker_id])]
    found: dict[str, list[dict]] = {k: [] for k in RELATIONS}
    for r in rows:
        for s, e, sent in sentences(r["text"]):
            if len(sent) > 600:
                continue
            for hit in classify_sentence(sent):
                found[hit["relation"]].append({
                    "target": hit["target"], "cue": hit["cue"], "sentence": sent, "passage_id": r["id"], "work_id": r["work_id"],
                    "work": r["work"], "year": r["year"], "page": r["page"], "printed_page": r["printed_page"],
                    "method": "rules", "confidence": 0.6 if hit["target"] else 0.45})
    out = {}
    for rel, items in found.items():
        grouped: dict[str, list[dict]] = {}
        for it in items:
            grouped.setdefault(it["target"].lower() or "(unnamed)", []).append(it)
        out[rel] = {"label": LABELS[rel], "count": len(items), "targets": len(grouped),
                    "items": sorted(items, key=lambda i: (i["year"] or 0, i["work_id"], i["page"])),
                    "by_target": sorted(({"target": v[0]["target"] or "(unnamed)", "n": len(v)} for v in grouped.values()),
                                       key=lambda x: (-x["n"], x["target"]))[:10]}
    return out
