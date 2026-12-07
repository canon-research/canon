"""Rule-based citation extraction.

Finds four kinds of citation in a held text, keeps where each one is (page, location),
how it is made (form), a context snippet and a confidence score:

- in-text parenthetical:  (Polanyi 1944, 57)  (Weber 1905; Tawney 1926)
- in-text narrative:      As Polanyi (1944) argued / Dobb's (1946) account
- footnotes / endnotes:   marker [^3] in the text, note "[^3]: Karl Polanyi, *Title* (..., 1944), 57."
                          "Ibid." notes inherit the previous note's citations
- reference-list entries that are not cited anywhere else in the text

The output is a list of plain dicts; `store.py` resolves names to persons and writes rows.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .names import parse_name, split_people

YEAR = r"(?:1[4-9]\d\d|20\d\d)"
NAME_TOKEN = r"[A-ZÀ-Þ][A-Za-zÀ-ÿ'’\-]+"
SURNAME = rf"(?:(?:de|van|von|van der|le|la|du) )?{NAME_TOKEN}"
SURNAMES = rf"{SURNAME}(?:(?:,? (?:and|&) |, ){SURNAME})*(?: et al\.)?"

PAREN_RE = re.compile(r"\(([^()]{4,240}?)\)")
PAREN_PART_RE = re.compile(
    rf"^(?:(?:see also|see|cf\.|also|e\.g\.,?|compare|following|after)\s+)?(?P<names>{SURNAMES}),?\s+(?P<year>{YEAR})[a-z]?(?:\s*[,:]\s*(?P<loc>[^;]+))?$"
)
NARRATIVE_RE = re.compile(
    rf"(?<![*\w])(?P<names>{SURNAMES})(?:'s|’s)?\s+\((?P<year>{YEAR})[a-z]?(?:\s*[,:]\s*[^)]{{1,30}})?\)"
)
MARKER_RE = re.compile(r"\[\^(\w{1,4})\](?!:)")
NOTE_DEF_RE = re.compile(r"^\s*\[\^(\w{1,4})\]:\s*(.+)$")
ENDNOTE_LINE_RE = re.compile(r"^\s*(\d{1,3})\.\s+(.+)$")
PDF_NOTE_LINE_RE = re.compile(rf"^\s*(\d{{1,3}})\.?\s+([A-ZÀ-Þ].{{10,}}\b{YEAR}\b.*)$")
PAGE_MARK_RE = re.compile(r"^\s*\[\[page\s+([^\]]+)\]\]\s*$", re.I)
NOTES_HEAD_RE = re.compile(r"^\s*(?:#+\s*)?(?:notes|endnotes)\s*$", re.I)
REFS_HEAD_RE = re.compile(r"^\s*(?:#+\s*)?(?:references|bibliography|works cited|literature cited)\s*$", re.I)
IBID_RE = re.compile(r"^\s*(?:ibid|ibidem|id)\b\.?", re.I)
REF_ENTRY_RE = re.compile(
    rf"^(?P<names>.+?)(?:\.\s+|\s*\(|,\s+)(?P<year>{YEAR})[a-z]?\)?\.?\s+(?P<title>.+)$"
)
TITLE_RE = re.compile(r"\*([^*]{2,300})\*|[\"“]([^\"”]{2,300})[\"”]")

STOPWORDS = {
    "In", "The", "A", "An", "As", "On", "See", "Cf", "And", "But", "For", "From", "By", "This", "That", "These",
    "Those", "His", "Her", "Their", "Its", "Our", "My", "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December", "Chapter", "Volume", "Vol", "Part",
    "Book", "Figure", "Table", "Section", "Since", "After", "Before", "Until", "Q", "A", "Spring", "Summer",
    "Autumn", "Winter", "Capital", "Grundrisse", "Introduction", "Preface", "Appendix", "Notes", "Edition",
    "Fall", "Year", "Years", "Act", "Acts", "Statute", "War", "Revolution", "Parliament", "Crown",
}


@dataclass
class Page:
    page: int  # 1-based file page
    printed: str | None
    text: str


@dataclass
class Cite:
    """A parsed reference to a person (and maybe a specific work)."""
    surname: str
    given: str = ""
    title: str | None = None
    year: int | None = None


@dataclass
class RawEvent:
    page: int
    location: str
    form: str
    raw: str
    snippet: str
    cite: Cite
    confidence: float
    marker: str | None = None
    note_text: str | None = None


@dataclass
class Note:
    marker: str
    page: int
    text: str
    location: str  # footnote | endnote
    cites: list[Cite] = field(default_factory=list)
    inherited: bool = False


@dataclass
class Parsed:
    body: dict[int, str]  # page -> body text
    notes: dict[str, Note]
    references: list[tuple[int, str, list[Cite]]]
    body_nsec: dict[int, int] = field(default_factory=dict)


# ---------------------------------------------------------------- pages

def split_text_pages(text: str) -> list[Page]:
    """Split plain text by [[page N]] markers or form feeds; else chunk by ~3000 chars."""
    lines = text.replace("\r\n", "\n").split("\n")
    if any(PAGE_MARK_RE.match(l) for l in lines):
        pages: list[Page] = []
        cur: list[str] = []
        printed = None
        for line in lines:
            m = PAGE_MARK_RE.match(line)
            if m:
                if cur and "".join(cur).strip():
                    pages.append(Page(len(pages) + 1, printed, "\n".join(cur).strip("\n")))
                cur, printed = [], m.group(1).strip()
            else:
                cur.append(line)
        if "".join(cur).strip():
            pages.append(Page(len(pages) + 1, printed, "\n".join(cur).strip("\n")))
        return pages
    if "\f" in text:
        return [Page(i + 1, None, t.strip("\n")) for i, t in enumerate(text.split("\f")) if t.strip()]
    pages, buf = [], ""
    for para in re.split(r"\n\s*\n", text):
        if len(buf) + len(para) > 3000 and buf:
            pages.append(Page(len(pages) + 1, None, buf.strip()))
            buf = ""
        buf += para + "\n\n"
    if buf.strip():
        pages.append(Page(len(pages) + 1, None, buf.strip()))
    return pages


# ---------------------------------------------------------------- note & reference parsing

def _split_outside_parens(s: str, sep: str = ";") -> list[str]:
    out, depth, cur = [], 0, ""
    for ch in s:
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth = max(0, depth - 1)
        if ch == sep and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    out.append(cur)
    return [p.strip() for p in out if p.strip()]


def _strip_md(s: str) -> str:
    return re.sub(r"[*_]", "", s).strip().strip(".,").strip()


def parse_note_segment(seg: str) -> list[Cite]:
    """'Karl Polanyi, *The Great Transformation* (New York, 1944), 57' -> [Cite]."""
    seg = seg.strip()
    tm = TITLE_RE.search(seg)
    if tm:
        names_part = seg[: tm.start()].rstrip(" ,")
    else:
        # 'Polanyi, The Great Transformation, 57' or 'Smith, op. cit.'
        names_part = seg.split(",")[0] if "," in seg else ""
    names_part = re.sub(r"^(?:see also|see|cf\.|compare|on this(?: point)?,? see(?: also)?|also)\s+", "", names_part, flags=re.I)
    if not names_part or len(names_part.split()) > 9:
        return []
    title = _strip_md(tm.group(1) or tm.group(2)) if tm else None
    after = seg[tm.end():] if tm else seg
    ym = re.search(rf"\b({YEAR})\b", after) or re.search(rf"\b({YEAR})\b", seg)
    year = int(ym.group(1)) if ym else None
    cites = []
    for nm in split_people(names_part):
        p = parse_name(nm)
        if p and p[0] not in STOPWORDS:
            cites.append(Cite(p[0], p[1], title, year))
    return cites


def inline_cites(text: str) -> list[tuple[re.Match, Cite, str]]:
    """Parenthetical and narrative cites inside running text: (match, cite, form)."""
    out = []
    for m in PAREN_RE.finditer(text):
        for part in _split_outside_parens(m.group(1)):
            pm = PAREN_PART_RE.match(part.strip())
            if not pm:
                continue
            for nm in re.split(r",? (?:and|&) |, ", pm.group("names").replace(" et al.", "")):
                p = parse_name(nm)
                if p and p[0] not in STOPWORDS:
                    out.append((m, Cite(p[0], p[1], None, int(pm.group("year"))), "parenthetical"))
    for m in NARRATIVE_RE.finditer(text):
        names = m.group("names").replace(" et al.", "")
        for nm in re.split(r",? (?:and|&) |, ", names):
            nm = nm.strip()
            if nm in STOPWORDS:
                continue
            p = parse_name(nm)
            if p:
                out.append((m, Cite(p[0], p[1], None, int(m.group("year"))), "explicit"))
    return out


def parse_reference(line: str) -> list[Cite]:
    line = line.strip().lstrip("-•* ").strip()
    m = REF_ENTRY_RE.match(line)
    if not m:
        return []
    names = m.group("names").strip().rstrip(",.")
    title_m = TITLE_RE.search(m.group("title"))
    title = _strip_md(title_m.group(1) or title_m.group(2)) if title_m else _strip_md(m.group("title").split(". ")[0])
    year = int(m.group("year"))
    # 'Marx, Karl, and Friedrich Engels' / 'Polanyi, Karl'
    parts = re.split(r",?\s+(?:and|&)\s+", names)
    cites = []
    for i, nm in enumerate(parts):
        p = parse_name(nm)
        if p and p[0] not in STOPWORDS:
            cites.append(Cite(p[0], p[1], title, year))
    return cites


# ---------------------------------------------------------------- document structure

CHAPTER_RE = re.compile(r"^\s*(?:#{1,3}\s+\S|(?:chapter|part)\s+[\divxlc]+\b)", re.I)


def parse_structure(pages: list[Page], pdf: bool = False) -> Parsed:
    body: dict[int, list[str]] = {}
    body_nsec: dict[int, int] = {}
    notes: dict[str, Note] = {}
    refs: list[tuple[int, str, list[Cite]]] = []
    section = "body"
    nsec = 0  # how many endnote sections we have entered (chapters may each have one)
    last_note: Note | None = None
    for pg in pages:
        body.setdefault(pg.page, [])
        in_foot = False
        lines = pg.text.rstrip().split("\n")
        for idx, line in enumerate(lines):
            s = line.strip()
            if REFS_HEAD_RE.match(s):
                section, in_foot, last_note = "refs", False, None
                continue
            if NOTES_HEAD_RE.match(s):
                section, in_foot, last_note = "notes", False, None
                nsec += 1
                continue
            if section != "body" and (CHAPTER_RE.match(s) or (section == "refs" and len(s) > 300
                                                                and not re.search(YEAR, s[:120]))):
                section, last_note = "body", None  # a new chapter or plain prose after the notes
            if section == "body" and s in ("---", "***", "___", "* * *") and any(NOTE_DEF_RE.match(l) for l in lines[idx + 1:]):
                in_foot = True
                continue
            if section == "refs":
                if s:
                    refs.append((pg.page, s, parse_reference(s)))
                continue
            nd = NOTE_DEF_RE.match(line)
            if section == "notes" or in_foot or nd:
                loc = "endnote" if section == "notes" else "footnote"
                m = nd or (ENDNOTE_LINE_RE.match(line) if section == "notes" else None)
                if m:
                    key = f"{m.group(1)}@s{nsec}" if loc == "endnote" else f"{m.group(1)}@p{pg.page}"
                    if key in notes:
                        key = f"{key}#{len(notes)}"
                    last_note = Note(key, pg.page, m.group(2).strip(), loc)
                    notes[key] = last_note
                    notes.setdefault(m.group(1), last_note)  # plain-number fallback: first such note
                elif s and last_note is not None:
                    last_note.text += " " + s
                continue
            if pdf:
                m = PDF_NOTE_LINE_RE.match(line)
                # lower half of the page only
                if m and idx >= len(lines) * 0.5:
                    key = f"{m.group(1)}@p{pg.page}"
                    notes[key] = Note(key, pg.page, m.group(2).strip(), "footnote")
                    continue
            body[pg.page].append(line)
            body_nsec[pg.page] = nsec
    # parse note contents, resolving Ibid.
    prev: list[Cite] = []
    for note in _unique(notes.values()):
        cites: list[Cite] = []
        for seg in _split_outside_parens(note.text):
            if IBID_RE.match(seg):
                cites.extend(Cite(c.surname, c.given, c.title, c.year) for c in prev)
                note.inherited = True
                continue
            got = parse_note_segment(seg)
            if not got:
                got = [c for _, c, _ in inline_cites(seg)]
            cites.extend(got)
        note.cites = cites
        if cites:
            prev = cites
    return Parsed({p: "\n".join(ls) for p, ls in body.items()}, notes, refs, body_nsec)


def _unique(notes):
    seen, out = set(), []
    for n in notes:
        if id(n) not in seen:
            seen.add(id(n))
            out.append(n)
    return out


# ---------------------------------------------------------------- snippets

_SENT_END = re.compile(r"(?:(?<=[.!?])|(?<=[.!?][\"”’)]))\s+(?=[A-Z“\"(\[])|\n\s*\n")


def sentence_at(text: str, start: int, end: int, limit: int = 420) -> str:
    left = 0
    for m in _SENT_END.finditer(text, 0, start):
        left = m.end()
    m = _SENT_END.search(text, end)
    right = m.start() if m else len(text)
    s = text[left:right]
    s = MARKER_RE.sub("", s)
    s = re.sub(r"^\s*[QA]:\s*", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) > limit:
        # keep a window around the citation
        mid = max(0, (start - left) - limit // 2)
        if mid:
            sp = s.find(" ", mid)
            mid = sp + 1 if 0 < sp < mid + 30 else mid
        s = ("…" if mid else "") + s[mid: mid + limit].strip() + "…"
    return s


# ---------------------------------------------------------------- main entry

def extract(pages: list[Page], pdf: bool = False) -> list[RawEvent]:
    parsed = parse_structure(pages, pdf=pdf)
    events: list[RawEvent] = []
    printed = {p.page: p.printed for p in pages}
    used_notes: set[str] = set()

    for page, text in parsed.body.items():
        # notes, via their markers
        for m in MARKER_RE.finditer(text):
            key = m.group(1)
            n = parsed.body_nsec.get(page, 0)
            note = (parsed.notes.get(f"{key}@p{page}") or parsed.notes.get(f"{key}@s{n + 1}")
                    or parsed.notes.get(f"{key}@s{n}") or parsed.notes.get(key))
            if note is None:
                continue
            used_notes.add(note.marker)
            sent = sentence_at(text, m.start(), m.end())
            for c in note.cites:
                named = c.surname.lower() in sent.lower()
                conf = 0.8 if note.inherited else (0.9 if c.given and (c.title or c.year) else 0.75)
                events.append(RawEvent(page, note.location, "explicit" if named else "not_named", note.text[:300],
                                       sent, c, conf, marker=key, note_text=note.text))
        # inline citations
        for m, c, form in inline_cites(text):
            sent = sentence_at(text, m.start(), m.end())
            conf = 0.85 if form == "parenthetical" else 0.7
            events.append(RawEvent(page, "in_text", form, m.group(0), sent, c, conf))

    # notes whose marker we never found (e.g. PDFs where superscripts are lost)
    for note in _unique(parsed.notes.values()):
        if note.marker in used_notes:
            continue
        for c in note.cites:
            events.append(RawEvent(note.page, note.location, "not_named", note.text[:300], "", c,
                                   0.6 if pdf else 0.65, marker=note.marker, note_text=note.text))

    # reference-list entries: only those not cited elsewhere count as separate events
    cited = {(e.cite.surname.lower(), e.cite.year) for e in events}
    cited_names = {e.cite.surname.lower() for e in events}
    for page, raw, cites in parsed.references:
        for c in cites:
            if (c.surname.lower(), c.year) in cited or (c.year is None and c.surname.lower() in cited_names):
                continue
            events.append(RawEvent(page, "reference_list", "explicit", raw, raw, c, 0.9))
    for e in events:
        e.printed = printed.get(e.page)  # type: ignore[attr-defined]
    return events


def references_of(pages: list[Page], pdf: bool = False) -> list[tuple[int, str, list[Cite]]]:
    return parse_structure(pages, pdf=pdf).references
