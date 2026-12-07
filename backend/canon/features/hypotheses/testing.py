"""Test a claim against the corpus: find passages, judge each one's fit, summarise (DESIGN.md §3.8)."""
from __future__ import annotations

import re

from sqlalchemy.orm import Session

from ... import ai, embed
from .models import STANCES
from .retrieval import best_excerpt, body_text, key_terms, retrieve, sentences, stem

CONTRADICT_CUES = ("contrary to", "refute", "refutes", "refuted", "disprove", "deny", "denies", "denied", "reject",
                   "rejects", "rejected", "myth", "mistaken", "false", "falsely", "wrong", "misreads", "untenable")
WEAKEN_CUES = ("not", "never", "neither", "nor", "however", "but", "although", "rather than", "instead", "unlike",
               "despite", "limited", "little", "fails", "failed", "cannot", "hardly", "no longer", "in contrast",
               "whereas", "challenge", "challenges", "qualify")

SYSTEM = ("You are a careful research assistant for a scholar. You judge how a passage from a held text bears on a "
          "claim. Be conservative: use 'irrelevant' when the passage only shares vocabulary with the claim.")


def _words(s: str) -> list[str]:
    return re.findall(r"[^\W\d_]+(?:['’][a-z]+)?", s.lower())


def _has_cue(window: list[str], cues: tuple[str, ...]) -> str | None:
    text = " " + " ".join(window) + " "
    for c in cues:
        if f" {c} " in text:
            return c
    return None


def rule_judge(claim: str, text: str) -> dict:
    """Rule-based fit: overlap of the claim's key terms with the best sentence window; negation or contrast cues near
    an overlapping term turn support into weaken (contrast) or contradict (denial)."""
    terms = key_terms(claim, 10)
    stems = {stem(t) for t in terms}
    if not stems:
        return {"stance": "irrelevant", "reason": "The claim has no usable key terms."}
    sents = sentences(body_text(text) or text)
    best, best_i, best_hits = None, 0, set()
    for i, s in enumerate(sents):
        hit = {stem(w) for w in embed.tokens(s)} & stems
        if len(hit) > len(best_hits):
            best, best_i, best_hits = s, i, hit
    page_hits = {stem(w) for w in embed.tokens(body_text(text) or text)} & stems
    frac = len(best_hits) / len(stems)
    page_frac = len(page_hits) / len(stems)
    if best is None or (frac < 0.3 and page_frac < 0.6):
        return {"stance": "irrelevant", "reason": f"Shares only {len(page_hits)} of {len(stems)} key terms with the claim."}
    # cues count when they sit within five words of an overlapping claim term in the best sentence
    toks = _words(best)
    near: list[str] = []
    for k, w in enumerate(toks):
        if stem(w) in stems:
            near += toks[max(0, k - 5): k + 6]
    claim_neg = _has_cue(_words(claim), ("not", "no", "never", "rather than", "neither", "nor", "cannot"))
    contra = _has_cue(near, CONTRADICT_CUES)
    weak = _has_cue(near, WEAKEN_CUES)
    terms_txt = ", ".join(sorted(best_hits)[:4])
    if contra and not claim_neg:
        return {"stance": "contradict", "reason": f"Denial cue “{contra}” near the shared terms ({terms_txt})."}
    if weak and not claim_neg:
        return {"stance": "weaken", "reason": f"Contrast or negation cue “{weak}” near the shared terms ({terms_txt})."}
    if claim_neg and (weak or contra):
        return {"stance": "support", "reason": f"Passage also qualifies the shared terms ({terms_txt}), as the claim does."}
    if frac >= 0.5:
        return {"stance": "support", "reason": f"Covers {len(best_hits)} of {len(stems)} key terms ({terms_txt}) with no contrast cue."}
    if frac >= 0.3 and page_frac >= 0.6:
        return {"stance": "support", "reason": f"Page covers {len(page_hits)} of {len(stems)} key terms; the closest sentence has {len(best_hits)}."}
    return {"stance": "irrelevant", "reason": f"Only {len(best_hits)} of {len(stems)} key terms in one sentence."}


def counts_of(results: list[dict]) -> dict:
    c = {s: 0 for s in STANCES}
    for r in results:
        c[r["stance"]] += 1
    return c


def summary_fallback(claim: str, results: list[dict]) -> str:
    c = counts_of(results)
    n = len(results)
    if not n:
        return "No passages in this project's texts matched the claim's key terms."
    lead = max(("support", "weaken", "contradict"), key=lambda s: c[s])
    tone = {"support": "mostly supports it", "weaken": "mostly qualifies or weakens it",
            "contradict": "mostly contradicts it"}[lead] if c[lead] else "bears on it only loosely"
    if c["weaken"] + c["contradict"] and c["support"] and abs(c["support"] - (c["weaken"] + c["contradict"])) <= 1:
        tone = "is mixed"
    return (f"Of {n} passages examined, {c['support']} support, {c['weaken']} weaken, {c['contradict']} contradict "
            f"and {c['irrelevant']} are irrelevant: the evidence {tone}. (Counts-based summary; rule-based judgments, "
            "check each passage.)")


def run_test(db: Session, claim: str, tids: list[int], limit: int = 10, use_llm: bool = True) -> dict:
    """-> {"results": [...], "counts": {...}, "summary": str, "ai": {"classify": ..., "summary": ...}}"""
    cands = retrieve(db, claim, tids, limit=limit)
    terms = key_terms(claim)
    for c in cands:
        c["excerpt"] = best_excerpt(c["text"], terms)
    rules = [rule_judge(claim, c["text"]) for c in cands]

    def fb():
        return [{"i": i, **r} for i, r in enumerate(rules)]

    judged: dict[int, dict] = {}
    cls_meta = {"method": "heuristic", "provider": "none", "model": None, "cost_usd": 0.0, "note": "rule-based"}
    if cands:
        listing = "\n\n".join(f"[{i}] {c['thinker']}, {c['title']} ({c['year']}), p. {c['printed_page'] or c['page']}:\n{c['excerpt']}"
                              for i, c in enumerate(cands))
        prompt = (f"Claim: {claim}\n\nPassages:\n{listing}\n\nFor every passage decide whether it supports, weakens, "
                  "contradicts, or is irrelevant to the claim. Answer ONLY with a JSON list like "
                  '[{"i": 0, "stance": "support|weaken|contradict|irrelevant", "reason": "one short sentence"}].')
        res = ai.run(db, "hypotheses.test_claim.classify", SYSTEM, prompt, bulk=True, as_json=True, fallback=fb,
                     max_tokens=1500, use_llm=use_llm)
        cls_meta = res.as_dict()
        if isinstance(res.data, list):
            for d in res.data:
                try:
                    if isinstance(d, dict) and d.get("stance") in STANCES and 0 <= int(d["i"]) < len(cands):
                        judged[int(d["i"])] = {"stance": d["stance"], "reason": str(d.get("reason") or "")[:300]}
                except (TypeError, ValueError):
                    continue
        if res.method == "llm" and len(judged) < len(cands):
            cls_meta["note"] = (cls_meta.get("note") or "") + " Passages the model skipped were judged by rules."
    results = []
    for i, c in enumerate(cands):
        j = judged.get(i)
        method = "llm" if j and cls_meta["method"] == "llm" else "rules"
        j = j or rules[i]
        results.append({k: c[k] for k in ("work_id", "title", "year", "thinker_id", "thinker", "page", "printed_page",
                                          "excerpt", "score", "via")} | {"stance": j["stance"], "reason": j["reason"],
                                                                           "method": method})
    counts = counts_of(results)
    sum_meta = {"method": "heuristic", "provider": "none", "model": None, "cost_usd": 0.0, "note": "counts-based"}
    summary = summary_fallback(claim, results)
    if results:
        listing = "\n".join(f"- ({r['stance']}) {r['thinker']}, {r['title']}, p. {r['printed_page'] or r['page']}: {r['reason']}"
                            for r in results)
        prompt = (f"Claim: {claim}\n\nJudged passages:\n{listing}\n\nWrite one short paragraph (3-4 sentences) on how well the "
                  "claim fits this evidence: where it is strong, where it is contested, what is missing. Plain prose, no lists.")
        sres = ai.run(db, "hypotheses.test_claim.summary", SYSTEM, prompt, bulk=False, fallback=lambda: summary,
                      max_tokens=500, use_llm=use_llm)
        summary, sum_meta = (sres.text or summary).strip(), sres.as_dict()
    return {"results": results, "counts": counts, "summary": summary, "ai": {"classify": cls_meta, "summary": sum_meta}}
