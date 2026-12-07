"""Re-reading a claim: parse the footnote, find the held work and page, compare the quotation, weigh the reading."""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from ... import ai
from ...extract import STOPWORDS, YEAR, inline_cites, parse_note_segment
from ...models import Thinker, TextChunk, Work
from ...names import compatible, first_given, fold
from ..projects import thinker_ids

VERDICTS = ("accurate", "partly", "misleading", "unsupported")
QUOTE_RE = re.compile(r"[“\"]([^”\"]{12,})[”\"]")
ELLIPSIS_RE = re.compile(r"\s*(?:\[\s*\.\.\.\s*\]|\.\.\.|…)\s*")
PAGE_RE = re.compile(r"(?:\)\s*:|\bpp?\.|,|:)\s*(\d{1,4})(?:\s*[–-]\s*\d{1,4})?\s*\.?\s*$")
MARKER = re.compile(r"\[\^\w+\]|\[\d+\]|\s*[¹²³⁰-⁹]+")


def norm(s: str) -> str:
    """Quotes, dashes, hyphenation, markdown and whitespace flattened, so a quotation compares fairly."""
    s = MARKER.sub("", s)
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"').replace("–", "-").replace("—", "-")
    s = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", s)
    s = re.sub(r"[*_]", "", s)
    return re.sub(r"\s+", " ", s).strip()


def words(s: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", fold_keep(norm(s)))


def fold_keep(s: str) -> str:
    import unicodedata

    s = unicodedata.normalize("NFKD", s.lower())
    return "".join(ch for ch in s if not unicodedata.combining(ch))


# ---------------------------------------------------------------- footnote

def parse_footnote(footnote: str, text: str = "") -> dict:
    """-> {author, surname, given, title, year, page, raw}. Falls back to a (Name year, page) citation in the passage."""
    fn = re.sub(r"\s+", " ", MARKER.sub("", footnote or "")).strip()  # keep *italics*: they mark the title
    fn = re.sub(r"^\s*\(?\d{1,3}[.)]?\s+", "", fn) if re.match(r"^\s*\(?\d{1,3}[.)]\s", fn) else fn
    cites = []
    for seg in re.split(r";\s+(?=[A-Z])", fn):
        cites += parse_note_segment(seg)
    page = None
    m = PAGE_RE.search(fn)
    if m:
        page = m.group(1)
    if not cites and text:
        for _m, c, _s in inline_cites(text):
            cites.append(c)
            pm = re.search(rf"{c.year}[,:]?\s*(?:pp?\.\s*)?(\d{{1,4}})", _m.group(0)) if c.year else None
            if pm and not page:
                page = pm.group(1)
            break
    if not cites:
        return {"author": None, "surname": None, "given": "", "title": None, "year": None, "page": page, "raw": footnote}
    c = cites[0]
    if not c.year:
        ym = re.search(rf"\b({YEAR})\b", fn)
        c.year = int(ym.group(1)) if ym else None
    if page and c.year and int(page) == c.year:
        page = None
    return {"author": f"{c.given} {c.surname}".strip(), "surname": c.surname, "given": c.given, "title": c.title,
            "year": c.year, "page": page, "raw": footnote}


# ---------------------------------------------------------------- the held work and page

def _tokens(t: str | None) -> set[str]:
    return {w for w in re.findall(r"[a-z]{3,}", fold(t or "")) if w not in STOPWORDS}


def find_work(db: Session, project_id: int, parsed: dict) -> dict | None:
    """Best held work in the project for the cited author, title and year."""
    if not parsed.get("surname"):
        return None
    ids = thinker_ids(db, project_id)
    best, best_score = None, 0.0
    for t in db.scalars(select(Thinker).where(Thinker.id.in_(ids))):
        sur, _, giv = t.name.partition(",")
        if fold(sur) != fold(parsed["surname"]):
            continue
        if parsed.get("given") and giv.strip() and not compatible(first_given(parsed["given"]), first_given(giv)):
            continue
        for w in db.scalars(select(Work).where(Work.thinker_id == t.id)):
            want, have = _tokens(parsed.get("title")), _tokens(w.title)
            tscore = len(want & have) / len(want) if want else 0.0
            score = tscore * 2 + (1.0 if parsed.get("year") and w.year == parsed["year"] else 0.0) + 0.1
            if want and tscore < 0.5 and not (parsed.get("year") and w.year == parsed["year"]):
                continue
            if score > best_score:
                best, best_score = w, score
    if not best:
        return None
    return {"work": best, "score": round(best_score, 2)}


def locate_page(db: Session, work: Work, page: str | None) -> tuple[TextChunk | None, str]:
    if not page:
        return None, "no page in the footnote"
    first = re.match(r"\d+", page)
    key = first.group(0) if first else page
    ch = db.scalar(select(TextChunk).where(TextChunk.work_id == work.id, TextChunk.printed_page == key))
    if ch:
        return ch, f"printed page {key}"
    return None, f"printed page {key} is not in the held copy"


# ---------------------------------------------------------------- the quotation

def extract_quote(text: str) -> str:
    qs = [m.group(1) for m in QUOTE_RE.finditer(norm_quotes(text))]
    return max(qs, key=len).strip() if qs else ""


def norm_quotes(s: str) -> str:
    return s.replace("“", '"').replace("”", '"')


@dataclass
class Match:
    status: str  # exact | near | missing
    similarity: float
    excerpt: str
    diff: list[dict]
    page_hint: int | None = None


def _best_window(qw: list[str], sw: list[str]) -> tuple[float, int, int]:
    """Best-matching stretch of the source for the quoted words (ratio, start, end)."""
    n = len(qw)
    if not n or len(sw) == 0:
        return 0.0, 0, 0
    best = (0.0, 0, min(n, len(sw)))
    q = " ".join(qw)
    for width in {max(1, n - 2), n, n + 2}:
        for i in range(0, max(1, len(sw) - width + 1), max(1, n // 6)):
            seg = sw[i:i + width]
            if not set(seg) & set(qw):
                continue
            r = difflib.SequenceMatcher(None, q, " ".join(seg), autojunk=False).ratio()
            if r > best[0]:
                best = (r, i, i + width)
    # refine around the best start
    s0 = best[1]
    for i in range(max(0, s0 - max(2, n // 6)), min(len(sw), s0 + max(3, n // 6))):
        for width in range(max(1, n - 3), n + 4):
            seg = sw[i:i + width]
            r = difflib.SequenceMatcher(None, q, " ".join(seg), autojunk=False).ratio()
            if r > best[0]:
                best = (r, i, i + width)
    return best


def word_diff(qw: list[str], sw: list[str]) -> list[dict]:
    ops = []
    for tag, a0, a1, b0, b1 in difflib.SequenceMatcher(None, qw, sw, autojunk=False).get_opcodes():
        ops.append({"op": {"equal": "equal", "replace": "replace", "delete": "quote_only", "insert": "source_only"}[tag],
                    "quote": " ".join(qw[a0:a1]), "source": " ".join(sw[b0:b1])})
    return ops


def compare_quote(quote: str, page_text: str) -> Match:
    """Exact (after normalising quotes and whitespace), near (with similarity) or missing."""
    frags = [f for f in ELLIPSIS_RE.split(quote) if len(words(f)) >= 3] or [quote]
    sw_text = norm(page_text)
    sw = words(page_text)
    worst: Match | None = None
    for f in frags:
        qw = words(f)
        if " ".join(qw) in " ".join(sw):
            m = Match("exact", 1.0, "", [{"op": "equal", "quote": " ".join(qw), "source": " ".join(qw)}])
            m.excerpt = _excerpt(sw_text, " ".join(qw))
        else:
            r, a, b = _best_window(qw, sw)
            status = "near" if r >= 0.72 else "missing"
            seg = sw[a:b]
            m = Match(status, round(r, 3), " ".join(seg), word_diff(qw, seg) if status == "near" else [])
            if status == "near":
                m.excerpt = _excerpt(sw_text, " ".join(seg[:6])) or " ".join(seg)
        if worst is None or _rank(m) > _rank(worst) or (_rank(m) == _rank(worst) and m.similarity < worst.similarity):
            worst = m
    return worst


def _rank(m: Match) -> int:
    return {"exact": 0, "near": 1, "missing": 2}[m.status]


def _excerpt(text: str, needle: str, width: int = 260) -> str:
    low = fold_keep(text)
    i = low.find(needle[:40])
    if i < 0:
        return ""
    return ("…" if i > width else "") + text[max(0, i - width // 2): i + width].strip() + "…"


def search_work(db: Session, work: Work, quote: str) -> tuple[TextChunk | None, Match | None]:
    """When the cited page does not hold the quotation, look through the whole held text."""
    best: tuple[float, TextChunk, Match] | None = None
    for ch in db.scalars(select(TextChunk).where(TextChunk.work_id == work.id).order_by(TextChunk.page)):
        m = compare_quote(quote, ch.text)
        score = (2 - _rank(m)) + m.similarity
        if m.status != "missing" and (best is None or score > best[0]):
            best = (score, ch, m)
    return (best[1], best[2]) if best else (None, None)


# ---------------------------------------------------------------- weighing

def _claim_words(text: str, quote: str) -> set[str]:
    t = text.replace(quote, " ") if quote else text
    return {w for w in words(t) if len(w) > 3 and w not in STOPWORDS}


def overlap(text: str, quote: str, source_text: str) -> float:
    cw = _claim_words(text, quote)
    if not cw:
        return 0.0
    return len(cw & set(words(source_text))) / len(cw)


def rule_verdict(res: dict) -> dict:
    qs, ov = res["quote_status"], res["overlap"]
    sim = res.get("similarity") or 0.0
    if res["work_id"] is None:
        return {"verdict": "unchecked", "explanation": "The cited work is not among the texts you hold, so the claim cannot "
                "be checked against it. Add the work to the library or check the footnote's author, title and year."}
    if qs == "exact":
        if ov >= 0.2:
            return {"verdict": "accurate", "explanation": f"The quotation is word for word in the held text{res['where']}, and the "
                    f"surrounding claim shares {round(ov * 100)}% of its key words with that page."}
        return {"verdict": "partly", "explanation": f"The quotation is genuine{res['where']}, but little of the surrounding claim "
                f"({round(ov * 100)}% of its key words) appears on that page, so the reading may go beyond the source."}
    if qs == "near":
        v = "partly" if sim >= 0.88 else "misleading"
        return {"verdict": v, "explanation": f"The quoted words differ from the held text (similarity {round(sim * 100)}%); "
                f"see the word-level diff. Small changes may be transcription; larger ones change the sense."}
    if qs == "missing":
        return {"verdict": "unsupported", "explanation": "The quotation could not be found in the held text, on the cited "
                "page or elsewhere in the work."}
    if ov >= 0.35:
        return {"verdict": "partly", "explanation": f"No quotation to check; the claim shares {round(ov * 100)}% of its key "
                f"words with the cited page, which is consistent with it but not proof."}
    return {"verdict": "unsupported", "explanation": f"No quotation to check, and only {round(ov * 100)}% of the claim's key "
            f"words appear on the cited page."}


SYSTEM = ("You check whether a scholar's quotation or reading of another author is faithful to the source. You are given "
          "the claim, the footnote and the source page. Judge only from the source page. Answer with JSON only.")


def weigh(db: Session, text: str, footnote: str, res: dict, source_text: str, use_llm: bool = True) -> tuple[dict, ai.AIResult]:
    fb = rule_verdict(res)
    prompt = (f"CLAIM:\n{text[:1500]}\n\nFOOTNOTE:\n{footnote[:500]}\n\nQUOTATION CHECK: {res['quote_status']}"
              f"{' (similarity %d%%)' % round(res['similarity'] * 100) if res.get('similarity') else ''}\n\n"
              f"SOURCE PAGE:\n{source_text[:3500]}\n\nReturn {{\"verdict\": \"accurate|partly|misleading|unsupported\", "
              f"\"explanation\": \"two or three sentences\"}}.")
    if res["work_id"] is None:
        r = ai.run(db, "claims.weigh", SYSTEM, prompt, fallback=lambda: fb, use_llm=False)
        return fb, r
    r = ai.run(db, "claims.weigh", SYSTEM, prompt, bulk=False, as_json=True, max_tokens=500, fallback=lambda: fb,
               use_llm=use_llm)
    d = r.data if isinstance(r.data, dict) else {}
    if r.method == "llm" and (d.get("verdict") not in VERDICTS or not d.get("explanation")):
        r.method, r.note = "heuristic", "the model's answer was unusable; used the rule-based verdict"
        d = fb
    return {"verdict": d.get("verdict", fb["verdict"]), "explanation": str(d.get("explanation", fb["explanation"]))}, r


def check_claim(db: Session, project_id: int, text: str, footnote: str, use_llm: bool = True) -> dict:
    parsed = parse_footnote(footnote, text)
    quote = extract_quote(text)
    found = find_work(db, project_id, parsed)
    work = found["work"] if found else None
    res = {"work_id": work.id if work else None, "quote_status": "unchecked" if not work else "none", "similarity": None,
           "diff": [], "excerpt": "", "where": ""}
    chunk, how = (locate_page(db, work, parsed.get("page")) if work else (None, "the cited work is not held"))
    page_text, where_note = (chunk.text if chunk else ""), how
    if work and quote:
        m = compare_quote(quote, page_text) if chunk else None
        if m is None or m.status != "exact":
            ch2, m2 = search_work(db, work, quote)
            if m2 and (m is None or _rank(m2) < _rank(m) or (m2.status == m.status and m2.similarity > m.similarity)):
                if chunk and ch2.id != chunk.id:
                    where_note = f"{how}; the quotation is actually on printed page {ch2.printed_page or ch2.page}"
                elif not chunk:
                    where_note = f"{how}; found by searching the text, on printed page {ch2.printed_page or ch2.page}"
                chunk, m, page_text = ch2, m2, ch2.text
        if m is None:
            m = Match("missing", 0.0, "", [])
        res.update(quote_status=m.status, similarity=m.similarity, diff=m.diff, excerpt=m.excerpt)
    elif work:
        res["excerpt"] = (page_text[:300] + "…") if page_text else ""
    res["where"] = f" (page {chunk.printed_page or chunk.page})" if chunk else ""
    if not chunk and work:  # no page located: weigh against the whole text's best page for claim words
        page_text = " ".join(c.text for c in db.scalars(select(TextChunk).where(TextChunk.work_id == work.id)))
    res["overlap"] = overlap(text, quote, page_text) if work else 0.0
    verdict, r = weigh(db, text, footnote, res, page_text, use_llm)
    return {"parsed": parsed, "quote": quote, "work": work, "chunk": chunk, "resolution": {
        "work_score": found["score"] if found else None, "page": where_note,
        "work": (f"{work.thinker.name}: {work.title} ({work.year})" if work else "no held work matches the footnote")},
        "quote_status": res["quote_status"], "similarity": res["similarity"], "diff": res["diff"], "excerpt": res["excerpt"],
        "verdict": verdict["verdict"], "explanation": verdict["explanation"], "ai": r}
