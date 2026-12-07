"""Turn GROBID TEI XML into the extractor's structures (`extract.Cite`, `extract.RawEvent`, reference entries).

GROBID gives structured data the rule-based extractor has to guess at: the reference list as `<biblStruct>`
records, in-text pointers `<ref type="bibr" target="#b3">`, and footnotes `<note place="foot">`. Page numbers come
from `coords="page,x,y,w,h"` (1-based file pages). Standard library only.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

from .extract import STOPWORDS, Cite, IBID_RE, RawEvent, _split_outside_parens, inline_cites, parse_note_segment, sentence_at

TEI = "{http://www.tei-c.org/ns/1.0}"
XML_ID = "{http://www.w3.org/XML/1998/namespace}id"
YEAR_RE = re.compile(r"\b(1[4-9]\d\d|20\d\d)\b")


@dataclass
class GrobidResult:
    events: list[RawEvent] = field(default_factory=list)
    references: list[tuple[int, str, list[Cite]]] = field(default_factory=list)  # (page, raw, cites)

    def __bool__(self) -> bool:
        return bool(self.events or self.references)


def _page(el: ET.Element, default: int) -> int:
    """First page number in an element's coords ('3,56.1,100,300,12;3,...'), else `default`."""
    m = re.match(r"\s*(\d+)\s*,", el.get("coords") or "")
    return int(m.group(1)) if m else default


def _text(el: ET.Element, italics: bool = False, skip: tuple[str, ...] = ("note",)) -> str:
    """Flattened text of an element. Italic runs become *...* so note titles parse like the rule-based path."""

    def walk(e: ET.Element) -> str:
        out = e.text or ""
        for child in e:
            tag = child.tag.removeprefix(TEI)
            if tag not in skip:
                inner = walk(child)
                out += f"*{inner}*" if italics and tag == "hi" and "italic" in (child.get("rendition") or "") else inner
            out += child.tail or ""
        return out

    return re.sub(r"\s+", " ", walk(el)).strip()


@dataclass
class _Bibl:
    raw: str
    page: int
    cites: list[Cite]


def _parse_bibl(b: ET.Element, page: int) -> _Bibl:
    pg = _page(b, page)
    title_el = (b.find(f".//{TEI}analytic/{TEI}title") if b.find(f".//{TEI}analytic/{TEI}title") is not None
                else b.find(f".//{TEI}monogr/{TEI}title"))
    title = _text(title_el) if title_el is not None else None
    date = b.find(f".//{TEI}imprint/{TEI}date")
    ym = YEAR_RE.search((date.get("when") or _text(date)) if date is not None else "")
    year = int(ym.group(1)) if ym else None
    authors = b.findall(f".//{TEI}analytic/{TEI}author") or b.findall(f".//{TEI}monogr/{TEI}author")
    cites = []
    for a in authors:
        sn = a.find(f".//{TEI}surname")
        if sn is None or not _text(sn) or _text(sn) in STOPWORDS:
            continue
        given = " ".join(_text(f) for f in a.findall(f".//{TEI}forename"))
        cites.append(Cite(_text(sn), given, title or None, year))
    raw_el = next((n for n in b.findall(f"{TEI}note") if n.get("type") == "raw_reference"), None)
    raw = _text(raw_el) if raw_el is not None else ", ".join(
        x for x in ([f"{c.surname}, {c.given}".strip(", ") for c in cites] + [str(year or ""), title or ""]) if x)
    return _Bibl(raw, pg, cites)


def _sentence(text: str, start: int, end: int) -> str:
    return sentence_at(text, start, end)


def parse_tei(tei: str) -> GrobidResult:
    """Parse TEI into reference entries and citation events. Raises ET.ParseError on malformed XML."""
    root = ET.fromstring(tei.encode() if isinstance(tei, str) else tei)
    res = GrobidResult()
    bibls: dict[str, _Bibl] = {}
    page = 1
    # only <listBibl> entries are references; the header biblStruct describes the document itself
    entries = [b for lb in root.iter(f"{TEI}listBibl") for b in lb.findall(f"{TEI}biblStruct")]
    for b in entries:
        page = _page(b, page)
        bib = _parse_bibl(b, page)
        key = b.get(XML_ID)
        if key:
            bibls[key] = bib
        res.references.append((bib.page, bib.raw, bib.cites))

    body = root.find(f".//{TEI}text/{TEI}body")
    notes: dict[str, ET.Element] = {}
    for n in root.iter(f"{TEI}note"):
        if n.get("place") == "foot":
            notes[n.get(XML_ID) or f"n{len(notes)}"] = n

    pointer_snippet: dict[str, tuple[int, str]] = {}  # foot note id -> (page, sentence containing its marker)
    used_bibls: set[str] = set()
    page = 1
    if body is not None:
        for p in body.iter(f"{TEI}p"):
            page = _page(p, page)
            text, spans = _flatten(p, page)
            for start, end, ref, rpage in spans:
                kind, target = ref.get("type"), (ref.get("target") or "").lstrip("#")
                if kind == "foot":
                    pointer_snippet[target] = (rpage, _sentence(text, start, end))
                elif kind == "bibr" and target in bibls:
                    used_bibls.add(target)
                    bib, shown = bibls[target], text[start:end]
                    sent = _sentence(text, start, end)
                    form = "parenthetical" if shown.lstrip().startswith(("(", "[")) or not re.search(r"[A-Za-z]{3,}", shown) else "explicit"
                    for c in bib.cites:
                        res.events.append(RawEvent(rpage, "in_text", form, shown, sent, Cite(c.surname, c.given, c.title, c.year),
                                                   0.92))

    prev: list[Cite] = []
    for nid, n in notes.items():
        npage = _page(n, 1)
        marker = n.get("n")
        raw = _text(n, italics=True, skip=())
        ppage, sent = pointer_snippet.get(nid, (npage, ""))
        cites: list[Cite] = []
        inherited = False
        for seg in _split_outside_parens(raw):
            if IBID_RE.match(seg):
                cites.extend(Cite(c.surname, c.given, c.title, c.year) for c in prev)
                inherited = True
                continue
            cites.extend(parse_note_segment(seg) or [c for _, c, _ in inline_cites(seg)])
        if cites:
            prev = cites
        plain = raw.replace("*", "")
        for c in cites:
            named = bool(sent) and c.surname.lower() in sent.lower()
            conf = 0.8 if inherited else (0.9 if c.given and (c.title or c.year) else 0.75)
            res.events.append(RawEvent(ppage, "footnote", "explicit" if named else "not_named", plain[:300], sent, c,
                                       conf, marker=marker, note_text=plain))

    # reference-list entries not cited in the body count as events of their own, like the rule-based path
    for key, bib in bibls.items():
        if key in used_bibls:
            continue
        for c in bib.cites:
            if any(e.cite.surname.lower() == c.surname.lower() and e.location != "reference_list"
                   and (c.year is None or e.cite.year == c.year) for e in res.events):
                continue
            res.events.append(RawEvent(bib.page, "reference_list", "explicit", bib.raw, bib.raw, c, 0.9))
    return res


def _flatten(p: ET.Element, page: int) -> tuple[str, list[tuple[int, int, ET.Element, int]]]:
    """Paragraph text (footnote bodies excluded) and the character spans of its <ref> pointers."""
    out: list[str] = []
    spans: list[tuple[int, int, ET.Element, int]] = []
    pos = 0

    def add(s: str | None):
        nonlocal pos
        if s:
            out.append(s)
            pos += len(s)

    cur = next((_page(d, page) for d in p.iter() if d.get("coords")), page)  # pointers without coords inherit

    def walk(e: ET.Element):
        nonlocal cur
        add(e.text)
        for child in e:
            tag = child.tag.removeprefix(TEI)
            if tag == "ref":
                start = pos
                add(_text(child))
                cur = _page(child, cur)
                spans.append((start, pos, child, cur))
            elif tag != "note":
                walk(child)
            add(child.tail)

    walk(p)
    return "".join(out), spans
