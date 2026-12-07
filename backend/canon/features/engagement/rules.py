"""The default schema and the rule-based classifier (always available, free, no AI)."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Iterable

NA = "not_assessed"

DEFAULT_DEPTHS = [
    {"key": "central", "label": "Central", "weight": 1.0},
    {"key": "substantive", "label": "Substantive", "weight": 0.6},
    {"key": "supporting", "label": "Supporting", "weight": 0.3},
    {"key": "passing", "label": "Passing", "weight": 0.1},
]
NA_DEPTH = {"key": NA, "label": "Not assessed", "weight": 0.0}

DEFAULT_RELATIONS = [
    {"key": "builds-on", "label": "builds on", "cues": [
        "builds on", "building on", "built on", "drawing on", "draws on", "following *", "follows", "extends", "develops",
        "elaborates", "as * showed", "as * has shown", "as * argued", "as * demonstrated", "as * has argued", "owes"]},
    {"key": "criticizes", "label": "criticizes", "cues": [
        "against", "criticiz", "criticis", "critique", "fails to", "failed to", "flaw", "mistaken", "objection",
        "rejects", "challenge", "overlooks", "neglects", "ignores", "limitation", "less developed",
        "too narrow", "cannot explain"]},
    {"key": "ally", "label": "ally", "cues": [
        "persuasive", "convincing", "agree", "in agreement", "shares", "shared view", "confirms", "corroborat",
        "rightly", "compelling", "echoes"]},
    {"key": "comparison", "label": "comparison", "cues": [
        "compare", "compared", "comparison", "unlike", "contrast", "whereas", "similar to", "parallel", "likewise",
        "differs from", "by comparison", "in the same way"]},
    {"key": "evidence", "label": "evidence", "cues": [
        "evidence", "data", "shows that", "documents", "archive", "archival", "statistics", "figures", "records show",
        "empirical", "case study", "demonstrates"]},
    {"key": "subject", "label": "subject", "cues": [
        "interpretation of", "reception of", "reading of", "scholarship on", "legacy of", "study of", "biography",
        "the thought of", "the work of"]},
    {"key": "cites", "label": "cites", "cues": []},  # the fallback: cited, with no further relation detected
    {"key": "misreads", "label": "misreads", "cues": [
        "misread", "misreading", "mischaracteri", "misunderstand", "misrepresent", "distort", "caricature",
        "wrongly attribut", "misattribut"]},
]
FALLBACK_RELATION = "cites"


def natural(name: str) -> str:
    """"Polanyi, Karl" -> "Karl Polanyi"."""
    sur, _, given = name.partition(",")
    return f"{given.strip()} {sur.strip()}".strip() if given.strip() else sur.strip()


def default_schema() -> dict:
    return {"name": "Default", "depths": DEFAULT_DEPTHS, "relations": DEFAULT_RELATIONS}


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def clean_schema(name: str, depths: list[dict], relations: list[dict]) -> tuple[list[dict], list[dict]]:
    """Validate a user-defined schema: 2-8 depth levels (deepest first) and 1-16 relation labels."""
    levels, seen = [], set()
    for d in depths:
        label = str(d.get("label", "")).strip()
        key = slug(str(d.get("key") or label))
        if not label or not key or key == NA or key in seen:
            continue
        seen.add(key)
        levels.append({"key": key, "label": label[:40]})
    if not 2 <= len(levels) <= 8:
        raise ValueError("a depth scale needs between 2 and 8 distinct levels, deepest first")
    raw = [d.get("weight") for d in depths if slug(str(d.get("key") or d.get("label", ""))) in seen]
    for i, lv in enumerate(levels):
        w = raw[i] if i < len(raw) and isinstance(raw[i], (int, float)) else None
        lv["weight"] = round(float(w), 3) if w is not None else round((len(levels) - i) / len(levels), 3)
    rels, seen = [], set()
    for r in relations:
        label = str(r.get("label", "")).strip()
        key = slug(str(r.get("key") or label))
        if not label or not key or key in seen:
            continue
        seen.add(key)
        cues = [str(c).strip().lower() for c in (r.get("cues") or []) if str(c).strip()]
        rels.append({"key": key, "label": label[:40], "cues": cues[:40]})
    if not 1 <= len(rels) <= 16:
        raise ValueError("a relation vocabulary needs between 1 and 16 labels")
    return levels, rels


@dataclass
class Passage:
    event_id: int
    work_id: int
    year: int | None
    page: int
    printed_page: str | None
    location: str
    form: str
    snippet: str
    note_text: str | None
    cited_work_id: int | None
    title: str = ""

    @property
    def text(self) -> str:
        return f"{self.snippet or ''} {self.note_text or ''}".strip()


_CUE_RE: dict[str, re.Pattern] = {}


def cue_regex(cue: str) -> re.Pattern:
    r = _CUE_RE.get(cue)
    if r is None:
        r = re.compile(r"\b" + re.escape(cue).replace(r"\*", r".{1,40}?"), re.I)
        _CUE_RE[cue] = r
    return r


def find_cues(text: str, relations: list[dict]) -> dict[str, list[str]]:
    """{relation key: [cue phrases found]} for a passage."""
    out: dict[str, list[str]] = {}
    for rel in relations:
        hits = []
        for c in rel.get("cues", []):
            m = cue_regex(c).search(text)
            if m:
                hits.append(m.group(0).strip().lower())
        if hits:
            out[rel["key"]] = hits
    return out


def depth_levels(depths: list[dict]) -> list[dict]:
    return [d for d in depths if d["key"] != NA]


def level_for(score: float, depths: list[dict]) -> dict:
    """Map a 0-1 score to a level of the scale (deepest first), in equal bands."""
    lv = depth_levels(depths)
    idx = min(len(lv) - 1, max(0, math.ceil((1 - score) * len(lv)) - 1))
    return lv[idx]


def depth_weight(depths: list[dict], key: str) -> float:
    for d in depths:
        if d["key"] == key:
            return float(d.get("weight", 0))
    return 0.0


def score_passages(ps: list[Passage], cue_events: int) -> float:
    n = len(ps)
    if not n:
        return 0.0
    texts = len({p.work_id for p in ps})
    non_ref = sum(1 for p in ps if p.location != "reference_list") / n
    explicit = sum(1 for p in ps if p.form == "explicit") / n
    in_text_named = sum(1 for p in ps if p.location == "in_text" and p.form == "explicit") / n
    words = sum(len((p.snippet or "").split()) for p in ps) / n
    s = (0.30 * min(1.0, math.log(1 + n) / math.log(15)) + 0.20 * min(1.0, (texts - 1) / 4)
         + 0.10 * non_ref + 0.08 * explicit + 0.05 * in_text_named + 0.07 * min(1.0, words / 70)
         + 0.20 * min(1.0, cue_events / 3))
    if non_ref == 0:
        s = min(s, 0.15)
    if n == 1:
        s = min(s, 0.22)
    elif texts == 1 and n <= 2:
        s = min(s, 0.4)
    return min(1.0, s)


def where_phrase(ps: list[Passage]) -> str:
    names = {"in_text": "in the running text", "footnote": "in footnotes", "endnote": "in endnotes",
             "reference_list": "only in reference lists"}
    counts: dict[str, int] = {}
    for p in ps:
        counts[p.location] = counts.get(p.location, 0) + 1
    top = sorted(counts, key=lambda k: -counts[k])[:2]
    return " and ".join(names.get(k, k) for k in top)


def classify(thinker_surname: str, person_name: str, ps: list[Passage], schema_depths: list[dict],
             schema_relations: list[dict], total_texts: int | None = None, seen_total: int | None = None) -> dict:
    """Rule-based judgment from counts, placement, form, passage length and cue phrases."""
    total = seen_total if seen_total is not None else len(ps)
    if not ps:
        return {"depth": NA, "relations": [], "rationale": "No citation records were available to judge.",
                "summary": "Not assessed", "evidence": [], "located": 0, "total": total}
    cues_by_event: dict[int, dict[str, list[str]]] = {p.event_id: find_cues(p.text, schema_relations) for p in ps}
    rel_events: dict[str, list[int]] = {}
    for eid, found in cues_by_event.items():
        for k in found:
            rel_events.setdefault(k, []).append(eid)
    cue_events = sum(1 for f in cues_by_event.values() if f)
    score = score_passages(ps, cue_events)
    level = level_for(score, schema_depths)
    keys = {r["key"] for r in schema_relations}
    relations = [{"label": r["key"], "event_ids": rel_events[r["key"]]} for r in schema_relations if r["key"] in rel_events]
    if not relations and FALLBACK_RELATION in keys:
        relations = [{"label": FALLBACK_RELATION, "event_ids": [p.event_id for p in ps]}]
    labels = {r["key"]: r["label"] for r in schema_relations}
    # evidence: passages that carry cues first, then the longest in-text ones
    ranked = sorted(ps, key=lambda p: (-len(cues_by_event[p.event_id]), p.location == "reference_list", -len(p.snippet or "")))
    evidence = [p.event_id for p in ranked[:6]]
    texts = len({p.work_id for p in ps})
    years = [p.year for p in ps if p.year]
    span = f" ({min(years)}–{max(years)})" if years else ""
    of = f"in {texts} of {thinker_surname}'s {total_texts} texts" if total_texts else f"in {texts} text{'s' if texts != 1 else ''}"
    forms = sum(1 for p in ps if p.form == "explicit")
    form_txt = "named explicitly" if forms * 2 >= len(ps) else "mostly without naming them in the sentence"
    bits = [f"{thinker_surname} cites {person_name} {len(ps)} time{'s' if len(ps) != 1 else ''} {of}{span}, "
            f"{where_phrase(ps)}, {form_txt}."]
    if rel_events:
        shown = []
        for k, ids in sorted(rel_events.items(), key=lambda kv: -len(kv[1]))[:3]:
            phrases = sorted({c for f in cues_by_event.values() for c in f.get(k, [])})[:2]
            shown.append(f"\"{phrases[0]}\" signals {labels.get(k, k)}" if phrases else labels.get(k, k))
        bits.append("Cue words in the passages: " + "; ".join(shown) + ".")
    bits.append(f"Rated {level['label'].lower()} by rules from counts, placement and cue words; the argument itself was not read.")
    rel_txt = ", ".join(labels.get(r["label"], r["label"]) for r in relations[:3])
    summary = f"{level['label']}: {rel_txt or 'cited'} · {len(ps)}× in {texts} text{'s' if texts != 1 else ''}"
    return {"depth": level["key"], "relations": relations, "rationale": " ".join(bits), "summary": summary[:400],
            "evidence": evidence, "located": sum(1 for p in ps if p.snippet), "total": total, "score": round(score, 3)}


def explain_event(thinker_surname: str, person_name: str, p: Passage, same_text: int, same_person_total: int,
                  relations: Iterable[dict]) -> str:
    loc = {"in_text": "in the running text", "footnote": "in a footnote", "endnote": "in an endnote",
           "reference_list": "in the reference list"}.get(p.location, p.location)
    form = {"explicit": "naming the author in the sentence", "parenthetical": "through a parenthetical reference",
            "not_named": "without naming the author"}.get(p.form, p.form)
    page = f"p. {p.printed_page} (file page {p.page})" if p.printed_page and str(p.printed_page) != str(p.page) else f"p. {p.page}"
    s = [f"In {p.title or 'this text'}{f' ({p.year})' if p.year else ''}, {page}, {thinker_surname} cites {person_name} {loc}, {form}."]
    found = find_cues(p.text, list(relations))
    nontrivial = {k: v for k, v in found.items() if v}
    if nontrivial:
        s.append("The wording suggests " + "; ".join(f"{k.replace('-', ' ')} (\"{v[0]}\")" for k, v in list(nontrivial.items())[:3]) + ".")
    else:
        s.append("No cue words suggest more than a plain citation here.")
    if same_text > 1:
        s.append(f"This is one of {same_text} places in the same text that cite {person_name}.")
    s.append(f"Across the corpus {person_name} is cited {same_person_total} times by {thinker_surname}. Explained by rules, without reading the argument.")
    return " ".join(s)
